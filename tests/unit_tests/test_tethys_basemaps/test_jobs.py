import json
from unittest import mock

from django.db import transaction
import pytest

import tethys_basemaps.jobs as jobs
from tethys_basemaps.tasks import dask_task_state


def test_run_basemap_task_inline():
    mock_func = mock.MagicMock()
    mock_handler = mock.MagicMock()

    result = jobs.run_basemap_task(
        mock_func,
        1,
        2,
        name="Test Task",
        user=None,
        result_path="/data/test.result.json",
        non_dask_result_handler=mock_handler,
        cancel_path="/data/test.cancel",
    )

    mock_func.assert_called_once_with(1, 2, cancel_path="/data/test.cancel")
    mock_handler.assert_called_once_with(mock_func.return_value)
    assert result is None


@mock.patch("tethys_compute.models.DaskJob")
@mock.patch("cloudpickle.register_pickle_by_value")
def test_run_basemap_task_dask_with_notify(mock_register, mock_dask_job):
    mock_func = mock.MagicMock()
    mock_func.__name__ = "fake_task"
    mock_job = mock_dask_job.return_value
    mock_job._status = "PEN"
    notify = {"url": "http://tethys:8000/basemaps/done/1/", "token": "abc"}

    jobs.run_basemap_task(
        mock_func,
        1,
        name="Test Task",
        user=mock.MagicMock(),
        result_path="/data/test.result.json",
        non_dask_result_handler=mock.MagicMock(),
        dask_scheduler=mock.MagicMock(),
        notify=notify,
    )

    task = mock_job.client.submit.call_args.args[0]
    assert task.func.args == (mock_func, notify)


@mock.patch("tethys_compute.models.DaskJob")
@mock.patch("cloudpickle.register_pickle_by_value")
def test_run_basemap_task_dask_error(mock_register, mock_dask_job):
    mock_dask_job.return_value._status = "ERR"
    mock_func = mock.MagicMock()
    mock_func.__name__ = "fake_task"

    with pytest.raises(RuntimeError, match='Could not submit "Test Task"'):
        jobs.run_basemap_task(
            mock_func,
            name="Test Task",
            user=None,
            result_path="/data/test.result.json",
            non_dask_result_handler=mock.MagicMock(),
            dask_scheduler=mock.MagicMock(),
        )


@mock.patch("tethys_basemaps.jobs.os.remove")
def test_delete_safely(mock_remove):
    jobs.delete_safely("/data/test.result.json")

    mock_remove.assert_called_once_with("/data/test.result.json")


@mock.patch("tethys_basemaps.jobs.os.remove")
def test_delete_safely_no_path(mock_remove):
    jobs.delete_safely(None)

    mock_remove.assert_not_called()


@mock.patch("tethys_basemaps.jobs.os.remove", side_effect=FileNotFoundError)
def test_delete_safely_missing_file(mock_remove):
    jobs.delete_safely("/data/test.result.json")

    mock_remove.assert_called_once_with("/data/test.result.json")


def test_dask_task_state_no_key():
    mock_job = mock.MagicMock(key="")

    assert jobs._dask_task_state(mock_job) == ("unknown", None)


def test_dask_task_state_no_scheduler():
    mock_job = mock.MagicMock(key="test-key", scheduler=None)

    assert jobs._dask_task_state(mock_job) == ("unknown", None)


@mock.patch("tethys_basemaps.jobs.log")
@mock.patch("tethys_basemaps.jobs._open_client", side_effect=Exception("down"))
def test_dask_task_state_no_connection(mock_open, mock_log):
    mock_job = mock.MagicMock(key="test-key")

    assert jobs._dask_task_state(mock_job) == ("unknown", None)
    mock_log.exception.assert_called_once()


@mock.patch("tethys_basemaps.jobs._open_client")
def test_dask_task_state(mock_open):
    mock_job = mock.MagicMock(key="test-key")
    mock_client = mock_open.return_value
    mock_client.run_on_scheduler.return_value = ["erred", "Test error"]

    result = jobs._dask_task_state(mock_job)

    mock_open.assert_called_once_with(mock_job)
    mock_client.run_on_scheduler.assert_called_once_with(
        dask_task_state, key="test-key"
    )
    mock_client.close.assert_called_once()
    assert result == ("erred", "Test error")


@mock.patch("tethys_basemaps.jobs.log")
@mock.patch("tethys_basemaps.jobs._open_client")
def test_dask_task_state_run_error(mock_open, mock_log):
    mock_job = mock.MagicMock(key="test-key")
    mock_client = mock_open.return_value
    mock_client.run_on_scheduler.side_effect = Exception("Test error")

    assert jobs._dask_task_state(mock_job) == ("unknown", None)
    mock_log.exception.assert_called_once()
    mock_client.close.assert_called_once()


def test_refresh_from_result_file_applies_result(
    db, django_capture_on_commit_callbacks, tmp_path
):
    result_path = tmp_path / "test.result.json"
    progress_path = tmp_path / "test.progress.json"
    result_path.write_text(json.dumps({"ok": True}))
    progress_path.write_text(json.dumps({"done": 1, "total": 2}))
    mock_record = mock.MagicMock(
        result_path=str(result_path), progress_path=str(progress_path)
    )
    mock_apply = mock.MagicMock()

    with django_capture_on_commit_callbacks(execute=True):
        jobs.refresh_from_result_file(mock_record, mock_apply, "capture")

    mock_apply.assert_called_once_with({"ok": True})
    assert not result_path.exists()
    assert not progress_path.exists()


def test_refresh_from_result_file_rollback_keeps_files(
    db, django_capture_on_commit_callbacks, tmp_path
):
    result_path = tmp_path / "test.result.json"
    progress_path = tmp_path / "test.progress.json"
    result_path.write_text(json.dumps({"ok": True}))
    progress_path.write_text(json.dumps({"done": 1, "total": 2}))
    mock_record = mock.MagicMock(
        result_path=str(result_path), progress_path=str(progress_path)
    )
    mock_apply = mock.MagicMock()

    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(ValueError), transaction.atomic():
            jobs.refresh_from_result_file(mock_record, mock_apply, "capture")
            raise ValueError("The save failed")

    # The result can still be applied by a later refresh
    mock_apply.assert_called_once_with({"ok": True})
    assert result_path.exists()
    assert progress_path.exists()


def test_refresh_from_result_file_resumed_run_keeps_old_files(tmp_path):
    result_path = tmp_path / "old.result.json"
    progress_path = tmp_path / "old.progress.json"
    result_path.write_text(json.dumps({"ok": True}))
    progress_path.write_text(json.dumps({"done": 1, "total": 2}))
    new_progress_path = tmp_path / "old.progress.json"
    mock_record = mock.MagicMock(
        run_id="old-run",
        result_path=str(result_path),
        progress_path=str(progress_path),
    )

    def replace_run(result):
        mock_record.run_id = "new-run"
        mock_record.result_path = str(tmp_path / "old.result.json")
        mock_record.progress_path = str(new_progress_path)

    jobs.refresh_from_result_file(mock_record, replace_run, "capture")

    assert result_path.exists()
    assert progress_path.exists()
    assert new_progress_path.exists()


def test_refresh_from_result_file_fresh_run_removes_old_files(
    db, django_capture_on_commit_callbacks, tmp_path
):
    result_path = tmp_path / "old.result.json"
    progress_path = tmp_path / "old.progress.json"
    result_path.write_text(json.dumps({"ok": True}))
    progress_path.write_text(json.dumps({"done": 1, "total": 2}))
    new_progress_path = tmp_path / "new.progress.json"
    new_progress_path.write_text(json.dumps({"done": 0, "total": 2}))
    mock_record = mock.MagicMock(
        run_id="old-run",
        result_path=str(result_path),
        progress_path=str(progress_path),
    )

    def replace_run(result):
        mock_record.run_id = "new-run"
        mock_record.result_path = str(tmp_path / "new.result.json")
        mock_record.progress_path = str(new_progress_path)

    with django_capture_on_commit_callbacks(execute=True):
        jobs.refresh_from_result_file(mock_record, replace_run, "capture")

    assert not result_path.exists()
    assert not progress_path.exists()
    assert new_progress_path.exists()


@mock.patch("tethys_basemaps.jobs._dask_task_state")
def test_refresh_from_result_file_no_job(mock_state):
    mock_record = mock.MagicMock(result_path=None, job_id=None)
    mock_apply = mock.MagicMock()

    jobs.refresh_from_result_file(mock_record, mock_apply, "capture")

    mock_apply.assert_not_called()
    mock_state.assert_not_called()


@mock.patch("tethys_basemaps.jobs._dask_task_state", return_value=("processing", None))
def test_refresh_from_result_file_still_running(mock_state):
    mock_record = mock.MagicMock(result_path=None, job_id=1)
    type(mock_record).objects = mock.MagicMock()

    jobs.refresh_from_result_file(mock_record, mock.MagicMock(), "capture")

    mock_state.assert_called_once_with(mock_record.job)
    type(mock_record).objects.filter.assert_not_called()


@mock.patch("tethys_basemaps.jobs.delete_safely")
@mock.patch("tethys_basemaps.jobs._mark_basemap_as_failed", return_value=True)
@mock.patch(
    "tethys_basemaps.jobs._dask_task_state", return_value=("erred", "Test error")
)
def test_refresh_from_result_file_erred(mock_state, mock_mark, mock_delete):
    mock_record = mock.MagicMock(
        result_path=None, progress_path="/data/test.progress.json", job_id=1
    )

    jobs.refresh_from_result_file(mock_record, mock.MagicMock(), "capture")

    mock_mark.assert_called_once_with(
        mock_record, "The capture job failed on the Dask worker.\nTest error"
    )
    mock_delete.assert_called_once_with("/data/test.progress.json")


@mock.patch("tethys_basemaps.jobs.delete_safely")
@mock.patch("tethys_basemaps.jobs._mark_basemap_as_failed", return_value=False)
@mock.patch("tethys_basemaps.jobs._dask_task_state", return_value=("erred", None))
def test_refresh_from_result_file_erred_run_replaced(
    mock_state, mock_mark, mock_delete
):
    mock_record = mock.MagicMock(
        result_path=None, progress_path="/data/test.progress.json", job_id=1
    )

    jobs.refresh_from_result_file(mock_record, mock.MagicMock(), "generation")

    mock_mark.assert_called_once_with(
        mock_record, "The generation job failed on the Dask worker."
    )
    mock_delete.assert_not_called()


@mock.patch("tethys_basemaps.jobs._mark_basemap_as_failed", return_value=True)
@mock.patch("tethys_basemaps.jobs._dask_task_state", return_value=(None, None))
def test_refresh_from_result_file_finished_without_result(mock_state, mock_mark):
    mock_record = mock.MagicMock(result_path=None, progress_path=None, job_id=1)

    jobs.refresh_from_result_file(mock_record, mock.MagicMock(), "capture")

    mock_mark.assert_called_once()
    assert mock_mark.call_args.args[1].startswith(
        "The capture job finished without writing a result file."
    )


@mock.patch("tethys_basemaps.jobs._dask_task_state")
def test_refresh_from_result_file_result_written_late(
    mock_state, db, django_capture_on_commit_callbacks, tmp_path
):
    result_path = tmp_path / "test.result.json"
    mock_record = mock.MagicMock(
        result_path=str(result_path), progress_path=None, job_id=1
    )
    mock_objects = mock.MagicMock()
    type(mock_record).objects = mock_objects
    mock_apply = mock.MagicMock()

    # The task finishes and writes its result file while the scheduler is being asked
    def finish_task(job):
        result_path.write_text(json.dumps({"ok": True}))
        return None, None

    mock_state.side_effect = finish_task

    with django_capture_on_commit_callbacks(execute=True):
        jobs.refresh_from_result_file(mock_record, mock_apply, "capture")

    mock_apply.assert_called_once_with({"ok": True})
    mock_objects.filter.assert_not_called()


@mock.patch("tethys_basemaps.jobs._dask_task_state")
def test_refresh_from_result_file_skip_dask(mock_state):
    mock_record = mock.MagicMock(result_path=None, job_id=1)
    mock_objects = mock.MagicMock()
    type(mock_record).objects = mock_objects
    mock_apply = mock.MagicMock()

    jobs.refresh_from_result_file(mock_record, mock_apply, "capture", check_dask=False)

    mock_apply.assert_not_called()
    mock_state.assert_not_called()
    mock_objects.filter.assert_not_called()


def test_cancel_dask_task_no_key():
    mock_job = mock.MagicMock(key="")

    jobs.cancel_dask_task(mock_job)

    mock_job.scheduler.client.cancel.assert_not_called()


def test_cancel_dask_task_no_scheduler():
    mock_job = mock.MagicMock(key="test-key", scheduler=None)

    assert jobs.cancel_dask_task(mock_job) is None


@mock.patch("tethys_basemaps.jobs.log")
@mock.patch("tethys_basemaps.jobs._open_client", side_effect=Exception("down"))
def test_cancel_dask_task_no_connection(mock_open, mock_log):
    mock_job = mock.MagicMock(key="test-key")

    jobs.cancel_dask_task(mock_job)

    mock_log.exception.assert_called_once()


@mock.patch("dask.distributed.Future")
@mock.patch("tethys_basemaps.jobs._open_client")
def test_cancel_dask_task(mock_open, mock_future):
    mock_job = mock.MagicMock(key="test-key")
    mock_client = mock_open.return_value

    jobs.cancel_dask_task(mock_job)

    mock_future.assert_called_once_with("test-key", client=mock_client)
    mock_client.cancel.assert_called_once_with(mock_future.return_value, force=True)
    mock_client.close.assert_called_once()


@mock.patch("tethys_basemaps.jobs.log")
@mock.patch("dask.distributed.Future")
@mock.patch("tethys_basemaps.jobs._open_client")
def test_cancel_dask_task_error(mock_open, mock_future, mock_log):
    mock_job = mock.MagicMock(key="test-key")
    mock_client = mock_open.return_value
    mock_client.cancel.side_effect = Exception("Test error")

    jobs.cancel_dask_task(mock_job)

    mock_log.exception.assert_called_once()
    mock_client.close.assert_called_once()


def test_open_client_reloads_the_scheduler():
    mock_job = mock.MagicMock(scheduler_id=7)
    scheduler_cls = mock.MagicMock()
    mock_job.scheduler = mock.MagicMock(spec=[])  # no .client of its own
    with mock.patch(
        "tethys_basemaps.jobs.type", create=True, return_value=scheduler_cls
    ):
        client = jobs._open_client(mock_job)

    scheduler_cls.objects.get.assert_called_once_with(pk=7)
    assert client is scheduler_cls.objects.get.return_value.client


def test_cloudpickled_task_calls_and_pickles():
    import pickle

    task = jobs.CloudpickledTask(len)
    assert task.__name__ == "len"
    assert task([1, 2, 3]) == 3
    assert pickle.loads(pickle.dumps(task))([1]) == 1


def test_fail_if_inline_run_died_marks_failed(db, settings):
    from datetime import timedelta

    from django.utils import timezone

    from tethys_basemaps.models import BasemapImage

    settings.BASEMAP_INLINE_RUN_TIMEOUT = 60
    image = BasemapImage.objects.create(
        name="Test Image", status=BasemapImage.StatusChoices.PROCESSING
    )
    # A queryset update skips auto_now, so the run looks two minutes old
    BasemapImage.objects.filter(pk=image.pk).update(
        updated_at=timezone.now() - timedelta(seconds=120)
    )
    image.refresh_from_db()

    jobs._fail_if_inline_run_died(image, "basemap image")

    assert image.status == BasemapImage.StatusChoices.FAILED
    assert image.error_message.startswith(
        "The basemap image stopped before it finished"
    )
