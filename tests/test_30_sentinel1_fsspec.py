import pathlib
from unittest.mock import patch

import fsspec
import pytest
import rasterio
import xarray as xr

from xarray_sentinel import sentinel1

DATA_FOLDER = pathlib.Path(__file__).parent / "data"

SLC_IW = (
    DATA_FOLDER
    / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.SAFE"
)
SLC_IW1_VV_annotation = (
    DATA_FOLDER
    / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.SAFE"
    / "annotation"
    / "s1b-iw1-slc-vv-20210401t052624-20210401t052649-026269-032297-004.xml"
)
SLC_IW1_VV_calibration = (
    DATA_FOLDER
    / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.SAFE"
    / "annotation"
    / "calibration"
    / "calibration-s1b-iw1-slc-vv-20210401t052624-20210401t052649-026269-032297-004.xml"
)
SLC_IW1_VV_measurement = (
    DATA_FOLDER
    / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.SAFE"
    / "measurement"
    / "s1b-iw1-slc-vv-20210401t052624-20210401t052649-026269-032297-004.tiff"
)
SLC_S3_VV_annotation = (
    DATA_FOLDER
    / "S1A_S3_SLC__1SDV_20210401T152855_20210401T152914_037258_04638E_6001.SAFE"
    / "annotation"
    / "s1a-s3-slc-vv-20210401t152855-20210401t152914-037258-04638e-002.xml"
)
SLC_S3_VV_measurement = (
    DATA_FOLDER
    / "S1A_S3_SLC__1SDV_20210401T152855_20210401T152914_037258_04638E_6001.SAFE"
    / "measurement"
    / "s1a-s3-slc-vv-20210401t152855-20210401t152914-037258-04638e-002.tiff"
)
GRD_IW_VV_annotation = (
    DATA_FOLDER
    / "S1B_IW_GRDH_1SDV_20210401T052623_20210401T052648_026269_032297_ECC8.SAFE"
    / "annotation"
    / "s1b-iw-grd-vv-20210401t052623-20210401t052648-026269-032297-001.xml"
)


def test_get_fs_path() -> None:
    fs, path = sentinel1.get_fs_path(SLC_IW)

    assert isinstance(fs, fsspec.AbstractFileSystem)
    assert path == (SLC_IW / "manifest.safe").as_posix()

    fs2, path2 = sentinel1.get_fs_path(path, fs=fs)

    assert fs2 is fs
    assert path2 is path

    with pytest.raises(ValueError):
        sentinel1.get_fs_path("dummy*")

    with pytest.raises(ValueError):
        sentinel1.get_fs_path("*")


def test_open_dataset_zip_metadata() -> None:
    zip_path = (
        DATA_FOLDER
        / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.zip"
    )
    zip_urlpath = f"zip://*/manifest.safe::{zip_path}"
    expected_groups = {
        "IW1",
        "IW1/VV",
        "IW1/VV/gcp",
        "IW1/VV/attitude",
        "IW1/VV/orbit",
        "IW1/VV/calibration",
    }

    res = sentinel1.open_sentinel1_dataset(zip_urlpath)

    assert isinstance(res, xr.Dataset)
    assert set(res.attrs["subgroups"]) >= expected_groups

    res = sentinel1.open_sentinel1_dataset(zip_urlpath, group="IW1/VV/orbit")

    assert isinstance(res, xr.Dataset)
    assert res.sizes == {"axis": 3, "azimuth_time": 17}


def test_open_dataset_zip_data() -> None:
    pytest.importorskip("rasterio", minversion="1.5")
    zip_path = (
        DATA_FOLDER
        / "S1B_IW_SLC__1SDV_20210401T052622_20210401T052650_026269_032297_EFA4.zip"
    )
    zip_urlpath = f"zip://*/manifest.safe::{zip_path}"

    with (
        sentinel1.open_sentinel1_dataset(zip_urlpath, group="IW1/VV/0") as res,
        sentinel1.open_sentinel1_dataset(SLC_IW, group="IW1/VV/0") as expected,
    ):
        assert isinstance(res, xr.Dataset)
        assert res.sizes == {"slant_range_time": 21632, "azimuth_time": 1501}
        xr.testing.assert_equal(
            res.measurement[:40, :40].load(), expected.measurement[:40, :40].load()
        )


@pytest.mark.parametrize("cached", [False, True])
def test_open_measurement_in_memory(tmp_path: pathlib.Path, cached: bool) -> None:
    pytest.importorskip("rasterio", minversion="1.5")
    memory = fsspec.filesystem("memory")
    path = "/measurements/" + SLC_IW1_VV_measurement.name
    memory.pipe(path, SLC_IW1_VV_measurement.read_bytes())
    fs = memory
    if cached:
        fs = fsspec.filesystem("simplecache", fs=memory, cache_storage=str(tmp_path))
    try:
        with sentinel1.open_rasterio_dataarray(path, fs, chunks={}) as actual:
            with sentinel1.open_rasterio_dataarray(
                SLC_IW1_VV_measurement, None
            ) as expected:
                xr.testing.assert_equal(
                    actual[:, :40, :40].compute(), expected[:, :40, :40].load()
                )
        if cached:
            assert any(tmp_path.iterdir())
    finally:
        memory.rm(path)


def test_older_rasterio_keeps_native_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rasterio, "__version__", "1.4.4")
    fs = fsspec.filesystem("memory")
    error = rasterio.RasterioIOError("cannot open TIFF")
    with patch.object(xr, "open_dataarray", side_effect=error) as open_array:
        with pytest.raises(rasterio.RasterioIOError) as caught:
            sentinel1.open_rasterio_dataarray("/image.tiff", fs)
    assert caught.value is error
    open_array.assert_called_once()
