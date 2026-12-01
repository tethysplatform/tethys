import unittest
from unittest import mock

import numpy
import pytest
import rasterio
from rasterio.enums import ColorInterp
from rasterio.transform import from_bounds

import tethys_compute.tasks as tethys_compute_tasks


async def noop():
    pass


def raise_error():
    raise Exception()


class TestTasks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pass

    def tearDown(self):
        pass

    @mock.patch("tethys_compute.tasks._run_after_delay", new_callable=mock.MagicMock)
    @mock.patch("tethys_compute.tasks.asyncio.create_task")
    def test_create_task(self, mock_aio_ct, mock_run_delay):
        mock_func = mock.MagicMock()
        mock_coro = mock.MagicMock()
        mock_run_delay.return_value = mock_coro
        tethys_compute_tasks.create_task(mock_func)
        mock_aio_ct.assert_called_with(mock_coro)
        mock_run_delay.assert_called_with(
            mock_func, delay=0, periodic=False, count=None
        )

    @mock.patch("tethys_compute.tasks.logger")
    async def test_run_after_delay(self, mock_log):
        await tethys_compute_tasks._run_after_delay(
            noop, delay=0, periodic=False, count=None
        )
        mock_log.info.assert_called()

    @mock.patch("tethys_compute.tasks.logger")
    @mock.patch("tethys_compute.tasks.asyncio.sleep")
    async def test_run_after_delay_periodic(self, mock_sleep, mock_log):
        await tethys_compute_tasks._run_after_delay(
            noop, delay=30, periodic=True, count=2
        )
        mock_sleep.assert_called_with(30)
        mock_log.info.assert_called()

    @mock.patch("tethys_compute.tasks.logger")
    async def test_run_after_delay_exception(self, mock_log):
        await tethys_compute_tasks._run_after_delay(
            raise_error, delay=0, periodic=False, count=None
        )
        self.assertEqual(mock_log.info.call_count, 2)


def test_rgb_bands_palette():
    colormap = {0: (255, 0, 0, 255)}
    src = mock.Mock(count=1, colorinterp=[ColorInterp.palette])
    src.colormap.return_value = colormap

    assert tethys_compute_tasks._rgb_bands(src) == ([1, 1, 1], colormap)
    src.colormap.assert_called_once_with(1)


def test_rgb_bands_rgba():
    src = mock.Mock(
        count=4,
        colorinterp=[
            ColorInterp.red,
            ColorInterp.green,
            ColorInterp.blue,
            ColorInterp.alpha,
        ],
    )

    assert tethys_compute_tasks._rgb_bands(src) == ([1, 2, 3], None)


def test_rgb_bands_gray_with_alpha():
    src = mock.Mock(count=2, colorinterp=[ColorInterp.gray, ColorInterp.alpha])

    assert tethys_compute_tasks._rgb_bands(src) == ([1, 1, 1], None)


def test_rgb_bands_only_alpha():
    src = mock.Mock(count=1, colorinterp=[ColorInterp.alpha])

    assert tethys_compute_tasks._rgb_bands(src) == ([1, 1, 1], None)


def test_to_byte_uint8_unchanged():
    data = numpy.array([0, 100, 255], dtype="uint8")

    assert tethys_compute_tasks._to_byte(data) is data


def test_to_byte_clips_other_types():
    data = numpy.array([-5, 100, 300], dtype="int16")

    result = tethys_compute_tasks._to_byte(data)

    assert result.dtype == numpy.uint8
    assert result.tolist() == [0, 100, 255]


def test_warp_source_georeferenced(tmp_path):
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path,
        "w",
        driver="GTiff",
        width=4,
        height=4,
        count=3,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_bounds(-1, -1, 1, 1, 4, 4),
    ) as dst:
        dst.write(numpy.full((3, 4, 4), 100, dtype="uint8"))
    out_path = tmp_path / "warped.tif"

    result = tethys_compute_tasks._warp_source(
        {"path": str(source_path)}, str(out_path), None
    )

    assert result["epsg"] == 4326
    assert result["res"][0] > 0 and result["res"][1] > 0
    with rasterio.open(out_path) as warped:
        assert warped.crs.to_epsg() == 3857
        assert warped.count == 3
        assert warped.read(1)[warped.height // 2, warped.width // 2] == 100


def test_warp_source_placed_image(tmp_path):
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path, "w", driver="GTiff", width=4, height=4, count=1, dtype="uint8"
    ) as dst:
        dst.write(numpy.full((1, 4, 4), 50, dtype="uint8"))
    out_path = tmp_path / "warped.tif"

    result = tethys_compute_tasks._warp_source(
        {"path": str(source_path), "bounds": [-1, -1, 1, 1], "epsg": 4326},
        str(out_path),
        None,
    )

    assert result["epsg"] is None
    with rasterio.open(out_path) as warped:
        assert warped.crs.to_epsg() == 3857
        center = warped.height // 2, warped.width // 2
        # A gray image fills all three bands with its one band
        assert [warped.read(i)[center] for i in (1, 2, 3)] == [50, 50, 50]


def test_warp_source_placed_image_defaults_to_web_mercator(tmp_path):
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path, "w", driver="GTiff", width=4, height=4, count=1, dtype="uint8"
    ) as dst:
        dst.write(numpy.full((1, 4, 4), 50, dtype="uint8"))
    out_path = tmp_path / "warped.tif"

    tethys_compute_tasks._warp_source(
        {"path": str(source_path), "bounds": [0, 0, 1000, 1000], "epsg": None},
        str(out_path),
        None,
    )

    with rasterio.open(out_path) as warped:
        assert [round(v) for v in warped.bounds] == [0, 0, 1000, 1000]


def test_warp_source_no_georeferencing(tmp_path):
    source_path = tmp_path / "source.png"
    with rasterio.open(
        source_path, "w", driver="PNG", width=4, height=4, count=1, dtype="uint8"
    ) as dst:
        dst.write(numpy.zeros((1, 4, 4), dtype="uint8"))

    with pytest.raises(ValueError, match='"source.png" has no georeferencing.'):
        tethys_compute_tasks._warp_source(
            {"path": str(source_path)}, str(tmp_path / "out.tif"), None
        )


def test_warp_source_transparent_pixels_are_white(tmp_path):
    source_path = tmp_path / "source.tif"
    data = numpy.zeros((4, 4, 4), dtype="uint8")  # black everywhere
    data[3, :, :2] = 255  # opaque on the left half, transparent on the right
    with rasterio.open(
        source_path,
        "w",
        driver="GTiff",
        width=4,
        height=4,
        count=4,
        dtype="uint8",
        photometric="RGB",
        alpha="YES",
        crs="EPSG:3857",
        transform=from_bounds(0, 0, 4, 4, 4, 4),
    ) as dst:
        dst.write(data)
    out_path = tmp_path / "warped.tif"

    tethys_compute_tasks._warp_source({"path": str(source_path)}, str(out_path), None)

    with rasterio.open(out_path) as warped:
        red = warped.read(1)
        mask = warped.dataset_mask()
    assert red[0, 0] == 0  # opaque black stays black
    assert red[0, -1] == 255  # transparent is blended onto white
    assert mask[0, 0] == 255
    assert mask[0, -1] == 0


def test_warp_source_palette(tmp_path):
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path,
        "w",
        driver="GTiff",
        width=4,
        height=4,
        count=1,
        dtype="uint8",
        crs="EPSG:3857",
        transform=from_bounds(0, 0, 4, 4, 4, 4),
    ) as dst:
        dst.write(numpy.ones((1, 4, 4), dtype="uint8"))
        dst.write_colormap(1, {0: (0, 0, 0, 255), 1: (255, 0, 0, 255)})
    out_path = tmp_path / "warped.tif"

    tethys_compute_tasks._warp_source({"path": str(source_path)}, str(out_path), None)

    with rasterio.open(out_path) as warped:
        assert [warped.read(i)[0, 0] for i in (1, 2, 3)] == [255, 0, 0]


@mock.patch("tethys_basemaps.tasks._rgb_bands")
def test_warp_source_palette_ignores_out_of_range_values(mock_rgb_bands, tmp_path):
    mock_rgb_bands.return_value = (
        [1, 1, 1],
        {1: (0, 0, 255, 255), 300: (255, 255, 255, 255)},
    )
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path,
        "w",
        driver="GTiff",
        width=4,
        height=4,
        count=1,
        dtype="uint8",
        crs="EPSG:3857",
        transform=from_bounds(0, 0, 4, 4, 4, 4),
    ) as dst:
        dst.write(numpy.ones((1, 4, 4), dtype="uint8"))
    out_path = tmp_path / "warped.tif"

    tethys_compute_tasks._warp_source({"path": str(source_path)}, str(out_path), None)

    with rasterio.open(out_path) as warped:
        assert [warped.read(i)[0, 0] for i in (1, 2, 3)] == [0, 0, 255]


def test_warp_source_cancelled(tmp_path):
    source_path = tmp_path / "source.tif"
    with rasterio.open(
        source_path,
        "w",
        driver="GTiff",
        width=4,
        height=4,
        count=1,
        dtype="uint8",
        crs="EPSG:3857",
        transform=from_bounds(0, 0, 4, 4, 4, 4),
    ) as dst:
        dst.write(numpy.zeros((1, 4, 4), dtype="uint8"))
    cancel_path = tmp_path / "test.cancel"
    cancel_path.touch()
    out_path = tmp_path / "warped.tif"

    with pytest.raises(tethys_compute_tasks.BasemapTaskCancelled):
        tethys_compute_tasks._warp_source(
            {"path": str(source_path)}, str(out_path), str(cancel_path)
        )

    assert not out_path.exists()
