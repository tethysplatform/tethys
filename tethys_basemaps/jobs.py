"""
********************************************************************************
* Name: jobs.py
* Author: Jacob Johnson
* Created On: 2026
* Copyright: (c) Aquaveo 2026
********************************************************************************
"""

import contextlib
import json
import logging
import os

log = logging.getLogger(f"tethys.{__name__}")

JOB_LABEL = "tethys_basemaps"


class CloudpickledTask:
    def __init__(self, func, name=None):
        self.func = func
        self.__name__ = name or func.__name__  # Make sure the dask key remains readable

    def __call__(self, *args, **kwargs):
        return self.func(*args, **kwargs)

    def __reduce__(self):
        import cloudpickle

        return cloudpickle.loads, (cloudpickle.dumps(self.func),)


def _open_client(job):
    scheduler = type(job.scheduler).objects.get(pk=job.scheduler_id)
    return scheduler.client


def run_basemap_task(
    func,
    *args,
    name,
    user,
    result_path,
    non_dask_result_handler,
    dask_scheduler=None,
    notify=None,
    **kwargs,
):
    """
    Run a basemaps generation task using either dask or on the server inline.

    Returns:
        DaskJob or None: the submitted job, or None if the task ran inline.
    """
    if dask_scheduler is None:
        non_dask_result_handler(func(*args, **kwargs))
        return None

    import cloudpickle
    import functools
    from tethys_compute.models import DaskJob
    from . import mbtiles_utilities, tasks

    # Send task code to dask runner
    cloudpickle.register_pickle_by_value(tasks)
    cloudpickle.register_pickle_by_value(mbtiles_utilities)

    job = DaskJob(
        name=name, user=user, label=JOB_LABEL, scheduler=dask_scheduler, forget=True
    )
    job.save()

    task = CloudpickledTask(
        functools.partial(tasks.run_and_notify, func, notify), name=func.__name__
    )

    future = job.client.submit(
        task, *args, result_path=result_path, pure=False, **kwargs
    )
    job.execute(future)
    if job._status == "ERR":
        raise RuntimeError(f'Could not submit "{name}" to the Dask scheduler.')
    return job


def delete_safely(path):
    if path:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


def _dask_task_state(job):
    """
    The job's task state straight from the Dask scheduler: (state, error).
    """
    from .tasks import dask_task_state

    if not job.key or job.scheduler is None:
        return "unknown", None
    try:
        client = _open_client(job)
    except Exception:
        log.exception("Could not connect to the Dask scheduler for job %s", job.pk)
        return "unknown", None
    try:
        return tuple(client.run_on_scheduler(dask_task_state, key=job.key))
    except Exception:
        log.exception("Could not get the state of Dask task %s", job.key)
        return "unknown", None
    finally:
        client.close()


def _mark_basemap_as_failed(basemap, message):
    """
    Set the run this basemap was loaded with as failed.

    Returns:
        bool: True if it was marked as failed, False if that run had already finished,
            been cancelled, or been replaced by a new one.
    """
    from django.db import transaction

    model = type(basemap)
    with transaction.atomic():
        model.objects.select_for_update().get(pk=basemap.pk)
        updated = model.objects.filter(
            pk=basemap.pk, status="processing", run_id=basemap.run_id
        ).update(status="failed", error_message=message)
    basemap.refresh_from_db()
    return bool(updated)


def _fail_if_inline_run_died(record, job_type):
    """
    Mark an inline run as failed once it has exceeded the time limit.
    """
    from django.conf import settings
    from django.utils import timezone

    limit = settings.BASEMAP_INLINE_RUN_TIMEOUT
    if record.status != "processing" or record.updated_at is None:
        return
    if (timezone.now() - record.updated_at).total_seconds() < limit:
        return
    _mark_basemap_as_failed(
        record,
        f"The {job_type} stopped before it finished, probably because the web "
        "server timed out or ran out of memory. Choose a Dask scheduler and try again.",
    )


def refresh_from_result_file(record, apply_result, job_type, check_dask=True):
    """
    Applies the task's result file if it has appeared. Otherwise get the state of the dask

    job_type names the job in error messages, e.g. "generation" or "capture".
    """
    from django.db import transaction

    progress_path = getattr(record, "progress_path", None)

    def apply_if_ready():
        path = record.result_path
        try:
            with open(path) as fh:
                result = json.load(fh)
        except (TypeError, FileNotFoundError):
            # No result file found
            return False
        run_id = record.run_id
        apply_result(result)

        def delete_run_files():
            delete_safely(path)
            delete_safely(progress_path)

        # Delete this run's result and progress files, unless it was replaced by a
        # resumed run, which reuses the same paths
        if record.run_id == run_id or record.result_path != path:
            transaction.on_commit(delete_run_files)
        return True

    if apply_if_ready():
        return

    # If the result file isn't ready, check the status of the task
    if record.job_id is None:
        _fail_if_inline_run_died(record, job_type)
        return

    if not check_dask:
        return

    state, error = _dask_task_state(record.job)
    if state == "erred":
        message = f"The {job_type} job failed on the Dask worker." + (
            f"\n{error}" if error else ""
        )
    elif state is None:
        # If the state is None, the task may have finished, so check for the results file
        if apply_if_ready():
            return
        message = (
            f"The {job_type} job finished without writing a result file. Check that the Dask workers "
            "share the Tethys media directory at the same path, and that the Dask scheduler "
            "wasn't restarted mid-job."
        )
    else:
        return  # Task is still running or is in the queue, or can't reach the scheduler right now

    # Mark the run as failed if it's still processing, and get rid of the progress file.
    if _mark_basemap_as_failed(record, message):
        delete_safely(progress_path)


def cancel_dask_task(job):
    """
    Cancel the job's task in Dask if it hasn't started yet.
    """
    if not job.key or job.scheduler is None:
        return
    try:
        client = _open_client(job)
    except Exception:
        log.exception(f"Could not connect to the Dask scheduler to cancel job {job.pk}")
        return
    try:
        from dask.distributed import Future

        client.cancel(Future(job.key, client=client), force=True)
    except Exception:
        log.exception(f"Could not cancel Dask task {job.key}")
    finally:
        client.close()
