import json
import pathlib
import sys
import types
from typing import Any

import pytest
import xarray as xr
from click.testing import CliRunner

from xarray_sentinel import __main__

DATA_FOLDER = pathlib.Path(__file__).parent / "data"

GRD_IW = (
    DATA_FOLDER
    / "S1B_IW_GRDH_1SDV_20211223T051122_20211223T051147_030148_039993_5371.SAFE"
)
GRD_IW_NODE = "S01SIWGRD_20211223T051122_0025_B172_5371_039993"
SLC_S3 = (
    DATA_FOLDER
    / "S1A_S3_SLC__1SDV_20210401T152855_20210401T152914_037258_04638E_6001.SAFE"
)
SLC_S3_NODE = "S01SS3SLC_20210401T152855_0019_A213_6001_04638E"
SLC_WV = (
    DATA_FOLDER
    / "S1B_WV_SLC__1SSV_20210403T083025_20210403T084452_026300_032390_D542.SAFE"
)

runner = CliRunner()


def test_version() -> None:
    res = runner.invoke(__main__.app, ["--version"])

    assert res.exit_code == 0
    assert res.stdout.startswith("xarray-sentinel, version ")


def test_help() -> None:
    res = runner.invoke(__main__.app, [])

    assert "to-eopf-zarr" in res.output
    assert "info" in res.output


def test_info() -> None:
    res = runner.invoke(__main__.app, ["info", str(GRD_IW)])

    assert res.exit_code == 0
    assert json.loads(res.stdout)["id"] == GRD_IW_NODE

    # the WV test product has only the manifest
    res = runner.invoke(__main__.app, ["info", str(SLC_WV)])

    assert res.exit_code == 0
    assert json.loads(res.stdout)["properties"]["sar:instrument_mode"] == "WV"


def test_to_eopf_zarr(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the conversion needs zarr 3, the minimum version of the zarr extra is older
    pytest.importorskip("zarr", minversion="3")
    open_datatree = xr.open_datatree

    # the test products miss some files and the command has no option to skip them
    def open_available_files(*args: Any, **kwargs: Any) -> xr.DataTree:
        return open_datatree(*args, check_files_exist=True, **kwargs)

    monkeypatch.setattr(xr, "open_datatree", open_available_files)
    target = tmp_path / "product.zarr"

    res = runner.invoke(__main__.app, ["to-eopf-zarr", str(GRD_IW), str(target)])

    assert res.exit_code == 0
    # consolidated=True fails if the metadata are not consolidated
    datatree = open_datatree(target, engine="zarr", consolidated=True, chunks={})
    assert list(datatree.children) == [GRD_IW_NODE]
    grd = datatree[GRD_IW_NODE]["measurements"]["grd"]
    # the uint16 digital numbers are decoded with the _FillValue kept by the encoding
    assert grd.dtype == "float32"
    grd_metadata = target / GRD_IW_NODE / "measurements" / "grd" / "zarr.json"
    assert json.loads(grd_metadata.read_text())["codecs"][-1] == {
        "name": "blosc",
        "configuration": {
            "typesize": 2,
            "cname": "zstd",
            "clevel": 7,
            "shuffle": "shuffle",
            "blocksize": 0,
        },
    }
    # the small arrays keep the zarr default codec
    time_metadata = target / GRD_IW_NODE / "measurements" / "azimuth_time" / "zarr.json"
    assert json.loads(time_metadata.read_text())["codecs"][-1] == {
        "name": "zstd",
        "configuration": {"level": 0, "checksum": False},
    }
    assert grd.encoding["preferred_chunks"]["ground_range"] == 4096
    assert grd.encoding["preferred_chunks"]["azimuth_time"] == 4096


def test_to_eopf_zarr_slc(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("zarr", minversion="3")
    open_datatree = xr.open_datatree

    def open_available_files(*args: Any, **kwargs: Any) -> xr.DataTree:
        return open_datatree(*args, check_files_exist=True, **kwargs)

    monkeypatch.setattr(xr, "open_datatree", open_available_files)
    target = tmp_path / "product.zarr"

    res = runner.invoke(__main__.app, ["to-eopf-zarr", str(SLC_S3), str(target)])

    assert res.exit_code == 0
    datatree = open_datatree(target, engine="zarr", consolidated=True, chunks={})
    assert datatree[SLC_S3_NODE]["measurements"]["slc"].dtype == "complex64"
    slc_metadata = target / SLC_S3_NODE / "measurements" / "slc" / "zarr.json"
    # the complex64 is shuffled as float32, its real and imaginary parts
    assert json.loads(slc_metadata.read_text())["codecs"][-1] == {
        "name": "blosc",
        "configuration": {
            "typesize": 4,
            "cname": "zstd",
            "clevel": 7,
            "shuffle": "shuffle",
            "blocksize": 0,
        },
    }


def test_to_eopf_zarr_compression_level(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("zarr", minversion="3")
    open_datatree = xr.open_datatree

    def open_available_files(*args: Any, **kwargs: Any) -> xr.DataTree:
        return open_datatree(*args, check_files_exist=True, **kwargs)

    monkeypatch.setattr(xr, "open_datatree", open_available_files)
    target = tmp_path / "product.zarr"
    args = ["to-eopf-zarr", str(GRD_IW), str(target), "--compression-level", "1"]

    res = runner.invoke(__main__.app, args)

    assert res.exit_code == 0
    grd_metadata = target / GRD_IW_NODE / "measurements" / "grd" / "zarr.json"
    assert json.loads(grd_metadata.read_text())["codecs"][-1]["configuration"] == {
        "typesize": 2,
        "cname": "zstd",
        "clevel": 1,
        "shuffle": "shuffle",
        "blocksize": 0,
    }

    res = runner.invoke(__main__.app, [*args[:-1], "10"])

    assert res.exit_code == 2
    assert "Invalid value for '--compression-level'" in res.output


def test_to_eopf_zarr_without_zarr(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a None entry in sys.modules makes `import zarr` raise ModuleNotFoundError
    monkeypatch.setitem(sys.modules, "zarr", None)
    target = tmp_path / "product.zarr"

    res = runner.invoke(__main__.app, ["to-eopf-zarr", str(GRD_IW), str(target)])

    assert res.exit_code == 1
    assert "xarray-sentinel[zarr]" in res.output
    assert not target.exists()


def test_to_eopf_zarr_old_zarr(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # as in zarr 2, a zarr.codecs module without BloscCodec raises ImportError
    monkeypatch.setitem(sys.modules, "zarr.codecs", types.ModuleType("zarr.codecs"))
    target = tmp_path / "product.zarr"

    res = runner.invoke(__main__.app, ["to-eopf-zarr", str(GRD_IW), str(target)])

    assert res.exit_code == 1
    assert "zarr>=3" in res.output
    assert not target.exists()


def test_to_eopf_zarr_wv(tmp_path: pathlib.Path) -> None:
    pytest.importorskip("zarr", minversion="3")
    target = tmp_path / "product.zarr"

    res = runner.invoke(__main__.app, ["to-eopf-zarr", str(SLC_WV), str(target)])

    assert res.exit_code != 0
    assert isinstance(res.exception, ValueError)
    assert not target.exists()
