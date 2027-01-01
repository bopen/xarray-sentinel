# Sentinel-1 SAFE as an EOPF DataTree (beta)

The layout is the one written by the EOPF CPM 3.0 and validated in the [Plan](#plan). It
changes only to follow the EOPF format, see [What's new](whats-new.md).

Goal: open a Sentinel-1 L1 SAFE product as an `xr.DataTree` with the layout of the
ESA EOPF Zarr products. The CPM 2.8 products have a different layout, see
[Previous layout: CPM 2.8](#previous-layout-cpm-28).

```python
dt = xr.open_datatree("S1A_IW_SLC__1SDV_....SAFE", engine="sentinel-1")
```

## Decisions

- Target layout: EOPF CPM 3.0.
- Names, structure and dimensions follow EOPF exactly, values stay physically correct
  where EOPF is wrong, see [EOPF quirks](#eopf-quirks). The quirks are candidates for
  CPM bug reports.
- Entry point: `Sentinel1Backend.open_datatree` and `open_groups_as_dict`.
- Strict EOPF content: no groups that EOPF lacks, for now. See `azimuth_fm_rate` in
  [Open points](#open-points).
- The EOPF datasets are the base: `eopf_sentinel1` builds them from the `parse_xml`
  dicts with `get_tag`. The `sentinel1` openers become wrappers converting them back to
  the xarray-sentinel layout, with one `parse_xml` per call until all are ported. The
  xarray-sentinel layout may get the EOPF float32 where float64 doesn't matter and the
  additional EOPF variables, so the wrappers only rename, transpose and add attributes.
  Openers never exposed in the xarray-sentinel layout, like antenna pattern, are EOPF
  only.

## References

- CPM 3.0: the `eopf` 3.0.0 wheel on PyPI.
  - SAFE to EOPF mapping: `eopf/store/mapping/S01S{IW,EW,SM,WV}{SLC,GRD}_pv1.0.0_mv1.0.0.json`
  - reshaping: `eopf/store/product_specific/S01.py`, `S01GRHSafeFinalize` and
    `S01SXWSLCSafeFinalize`
  - node names: `eopf/store/mapping_manager.py`
- CPM 3.0 sample: `S1C_IW_SLC__1SDV_20260731T234807_20260731T234821_008794_0116E8_C079`
  in the `sentinel-1-l1-slc-zarr3` collection of https://stac.core.eopf.eodc.eu
- CPM 2.8 samples, the previous layout: collections `sentinel-1-l1-slc` and
  `sentinel-1-l1-grd` of the same STAC.

## Target layout

IW SLC: one node per swath and burst, 27 nodes for 3 swaths of 9 bursts, polarisations
stacked along `polarization`. Leaves list data variables only.

```
/                                   attrs: stac_discovery, other_metadata
└─ S01SIWSLC_20260731T234807_0014_C050_C079_0116E8_IW3_258176
   │                                attrs: stac_discovery, other_metadata, processing_history
   ├─ measurements
   │  └─ slc (polarization, azimuth_time, slant_range_time) complex64
   ├─ conditions
   │  ├─ antenna_pattern
   │  │  ├─ slant_range_time_ap, elevation_angle, incidence_angle (polarization, azimuth_time, count)
   │  │  └─ swath, roll, terrain_height (polarization, azimuth_time)
   │  ├─ attitude
   │  │  └─ q0, q1, q2, q3, wx, wy, wz, roll, pitch, yaw (azimuth_time)
   │  ├─ doppler_centroid
   │  │  ├─ data_dc_polynomial, geometry_dc_polynomial (polarization, azimuth_time, degree)
   │  │  └─ t0, data_dc_rms_error, data_dc_rms_error_above_threshold,
   │  │     fine_dce_azimuth_start_time, fine_dce_azimuth_stop_time (polarization, azimuth_time)
   │  ├─ gcp
   │  │  └─ latitude, longitude, height, incidence_angle, elevation_angle,
   │  │     azimuth_time_gcp, slant_range_time_gcp (polarization, azimuth_time, slant_range_time)
   │  └─ orbit
   │     └─ position, velocity (azimuth_time, axis)    axis = "x", "y", "z"
   └─ quality
      ├─ calibration
      │  └─ sigma_nought, beta_nought, gamma, dn (polarization, azimuth_time, slant_range_time)
      ├─ noise_range
      │  └─ noise_range_lut (polarization, azimuth_time, slant_range_time)
      └─ noise_azimuth
         ├─ noise_azimuth_lut (polarization, azimuth_time, swath)
         └─ first_azimuth_line, last_azimuth_line,
            first_range_sample, last_range_sample (polarization, swath)
```

Other product types, from the CPM code and not yet checked on samples:

- EW SLC: as IW with swaths `EW1` to `EW5`.
- SM SLC: one node, the measurement is not split.
- WV SLC: one node per vignette.
- GRD: one node, range dimension `ground_range`, measurement `grd` uint16, plus
  `conditions/coordinate_conversion`. We add `_FillValue` 0, the no-data value of the
  border, so xarray decodes `grd` to float32 with the border as NaN, EOPF has the Zarr
  `fill_value` 0 but no `_FillValue`.

Chunks, from the CPM mapping: TOPS SLC `{azimuth_time: whole burst, slant_range_time: 4096}`,
other types 4096 x 4096.

### Node names

```
S0{sat}S{mode}{type}_{start}_{duration:04}_{platform}{N:03}_{unique_id}_{datatake_id}[_{swath}_{burst_id}]
```

The values come from the manifest: `start` is `safe:startTime` truncated to seconds, the
mission digit is the last digit of `safe:platform/safe:familyName`, `platform` is
`safe:platform/safe:number` and `datatake_id` is `missionDataTakeID` as 6-digit hex.
`mode` is the beam for SM, e.g. `S01SS3SLC`, from the single `swaths` entry.
`N = (absolute_orbit - 73) // 175 + 1`, see quirk 5, `burst_id` is the burst index from
0 before IPF 3.40 and WV appends `_{WVn}_{image_number}`.

The SAFE name is parsed as well, `unique_id` (the CRC) and `duration` come from it:
the manifest has no unique id and a microsecond precision duration. A name that
disagrees with the manifest or cannot be parsed warns, the manifest wins for the fields
it has, `unique_id` is `UNKN` when it cannot be read and the duration falls back to the
difference of the truncated `safe:startTime` and `safe:stopTime`. The `_COG` suffix of
the COG products is dropped.

| SAFE | EOPF CPM 3.0 node |
|---|---|
| `S1C_IW_SLC__1SDV_20260731T234807_20260731T234821_008794_0116E8_C079` | `S01SIWSLC_20260731T234807_0014_C050_C079_0116E8_IW3_258176` |
| `S1C_IW_SLC__1SDH_20260531T194042_20260531T194109_007902_01011D_EC26` | `S01SIWSLC_20260531T194042_0027_C045_EC26_01011D_IW1_64850` |
| `S1C_IW_GRDH_1SDV_20261017T111256_20261017T111323_009924_013C8F_ECF5` | `S01SIWGRD_20261017T111256_0027_C057_ECF5_013C8F` |
| `S1D_IW_GRDH_1SDV_20261023T173456_20261023T173521_005145_009C11_F2F3_COG` | `S01SIWGRD_20261023T173456_0025_D029_F2F3_009C11` |

### Attributes

- root
  - `other_metadata`: `{"eopf_category": "eocontainer", "title": "S01SIWSLC"}`.
  - `stac_discovery`: the product level item from the manifest, with the product
    footprint as `geometry` and the product name as `id`.
- node
  - `stac_discovery`: manifest and annotation properties, `sar:relative_burst`, burst
    footprint as `geometry`.
  - `processing_history`: from the manifest `safe:processing`, keyed by output level from
    the lowest, plus an `xarray-sentinel` entry at the opening time, the same on every
    node.
  - `other_metadata`: keyed by polarisation, each with `eopf_category: "eoproduct"`,
    `title`, `image_number`, `quality_information`, `general_annotation`,
    `image_annotation` and `burst_timing`. `burst_timing` holds the node's burst entry of
    `swathTiming`, including the per-line `first_valid_sample` and `last_valid_sample`.

### Previous layout: CPM 2.8

Still served by the sample service: one node per polarisation, swath and burst, named
`..._{POL}_{swath}_{burst_id}`, with `line` and `pixel` coordinates, a
`conditions/burst_info` group and `swath_timing` instead of `burst_timing`, in Zarr v2.

## Differences from xarray-sentinel

| xarray-sentinel `group=` | EOPF | Differences |
|---|---|---|
| `IW1/VV`, `IW1/VV/<n>` | `measurements/slc`, `grd` | one node per burst instead of the swath image and burst crop, `measurement` is `slc` or `grd`, product attrs move to the node |
| `IW1/VV/orbit` | `conditions/orbit` | `(axis, azimuth_time)` is `(azimuth_time, axis)`, `axis` is `"x", "y", "z"` |
| `IW1/VV/attitude` | `conditions/attitude` | none |
| `IW1/VV/dc_estimate` | `conditions/doppler_centroid` | none |
| `IW1/VV/gcp` | `conditions/gcp` | snake_case names |
| none | `conditions/antenna_pattern` | EOPF only |
| `IW/VV/coordinate_conversion`, GRD only | `conditions/coordinate_conversion` | snake_case names |
| `IW1/VV/azimuth_fm_rate` | none | only in `other_metadata` |
| `IW1/VV/calibration` | `quality/calibration` | snake_case names, `(line, pixel)` is `(azimuth_time, slant_range_time\|ground_range)` with `line` and `pixel` as coordinates, GRD `pixel` is 2-D, see quirk 10 |
| `IW1/VV/noise_range` | `quality/noise_range` | as calibration |
| `IW1/VV/noise_azimuth` | `quality/noise_azimuth` | snake_case names, `(swath, line)` is `(azimuth_time, swath)` with `line` as coordinate |
| none | `burst_timing` attrs | per-line valid samples |

All EOPF groups except orbit and attitude also stack the polarisations along
`polarization`. Replica, reference replica and terrain height are only in
`other_metadata` in EOPF.

## EOPF quirks

What we do in each case follows the decisions above. Checked against `eopf` 3.1.0 with
`eopf-safe` 1.0.0rc1, the plugin that took over the SAFE conversion. The quirks fixed
there are marked and kept, as the other sections refer to them by number.

1. GCP `azimuth_time` is linear in `line` between the first and last product line times
   and ignores burst timing. In IW SLC it is up to ~300 ms (~2 km) away from the
   annotated GCP times. We use the annotated time of the first GCP column, as
   `open_gcp_dataset` does.
1. Doppler centroid `degree` is labelled `[2, 1, 0]` while the coefficients are in XML
   order d0, d1, d2, so `(c * x**c.degree).sum("degree")` is wrong. We label `[0, 1, 2]`.
1. `fine_dce_azimuth_start_time` and `fine_dce_azimuth_stop_time` are bool, with the
   `long_name` of `data_dc_rms_error_above_threshold`. We store datetimes.
1. Fixed in 3.1.0: TOPS burst `azimuth_time` spanned
   `lines_per_burst * azimuth_time_interval` over `lines_per_burst` points, the last
   line was one interval (~2 ms) late. Times are encoded in µs, still so in the 3.1.0
   GRDs. We use `start + k * azimuth_time_interval` in ns, as `crop_burst_dataset` does.
1. The name token `N` applies the S1A relative orbit formula to all platforms: S1C
   absolute orbit 7902 gives `045`, `sat:relative_orbit` is 31. It is an identifier, so
   we reproduce it.
1. `noise_azimuth`: blocks of a swath are concatenated keeping the first and last line
   and sample of the first block only, the EW GRD has 5 entries for its 21 blocks. Times
   are off as the linear grid of quirk 1, up to 378 ms in the EW SLC. All swath columns
   share the `azimuth_time` of the last swath (GRD has several), up to 440 lines off in
   the EW GRD. We use the burst-aware times of the measurement grid and keep one `swath`
   entry per block, aligned on their lines, with its own first and last line and sample:
   a swath label repeats when it has several blocks.
1. Wrong `long_name`s, e.g. `doppler_centroid/azimuth_time` "of terrain height
   measurement" and `noise_range/line` "image pixel".
1. `stac_discovery`, the CPM mapping and formatters:
   - `id` was the product class description, in 3.1.0 it is the SAFE name, the same for
     all the burst nodes. We use the node name.
   - Fixed in 3.1.0: `bbox` was `[max_lon, min_lat, min_lon, max_lat]` of the whole
     product footprint while `geometry` is the burst footprint. We use
     `[min_lon, min_lat, max_lon, max_lat]` of `geometry`.
   - `provider` instead of the STAC `providers`.
   - `processing:datetime` is the acquisition time, `processing:version` the CPM mapping
     version. We use the processing stop time and the IPF version.
   - `sar:center_frequency` is in Hz instead of GHz.
   - `sar:relative_burst` needs the SAR extension v1.3.1, the CPM declares v1.3.0.
   - the eopf extension URL does not exist, we use
     `https://cs-si.github.io/eopf-stac-extension/v1.2.0/schema.json`.
   - Fixed in 3.1.0: `detectionPerformed` and `thermalNoiseCorrectionPerformed` were
     non-STAC top-level keys, already in `other_metadata`, we drop them.
   - `links` points to a Zarr v2 `.zattrs.json`, we use none.
   - `eopf:instrument_mode` duplicates `sar:instrument_mode`, we drop it.
1. Fixed in 3.1.0: `processing_history` was a single `"Unknown"` entry with no time,
   inputs or outputs, as `ToProcessingHistory` tested lxml attributes with
   `"name" in node`, which checks the children. Still there: its `EOPF-CPM` conversion
   entry is dropped, as `extend_history` walks only the `eoproduct` nodes and the S01
   product nodes are `unknown`. We walk the manifest as CPM 2.8 did and add our own
   `xarray-sentinel` entry.
1. GRD `calibration` and `noise_range` `ground_range` is `pixel * range_pixel_spacing`
   of the first vector, while GRD vectors change their pixels at the sub-swath
   boundaries, which move in azimuth. In the EW GRD 28 of 38 noise range vectors differ
   from the first by up to 30 pixels (1.2 km), and a padded pixel gives a `ground_range`
   of 1.7e11 m. We keep `ground_range` as a dimension without coordinate and a 2-D
   `pixel` coordinate, padded with -1.
1. Fixed in 3.1.0: the `polarization` labels of the VV and VH products were swapped,
   seen in the IW SLC, the IW GRD and the StripMap GRD: the data of all the groups were
   stacked as VH, VV and labelled `["VV", "VH"]`, so the `VH` measurement held the VV
   TIFF. The HH and HV labels of the EW GRDs were right. We label the data with their
   own polarisation.
1. Doppler centroid `azimuth_time` of all the swaths is the one of the first swath:
   IW2 and IW3 are 7.2 ms and 2.5 ms off their annotation, while their polynomials are
   their own. We use the annotation of the swath.

## Open points

- `line` and `pixel` coordinates: CPM 2.8 has them, the CPM 3.0 sample does not. The
  CPM 3.0 code drops them from calibration and noise but builds them for gcp. We keep
  them in all groups that have them, as additional data is safe.
- `azimuth_fm_rate`, needed by sarsen: in EOPF it is only
  `other_metadata[pol]["general_annotation"]["azimuth_fm_rate_list"]`.
- `zarr_conventions`, `spatial:bbox` and `proj:code` on the CPM 3.0 sample come from the
  sample service GeoZarr post-processing: out of scope.
- `calibrate_amplitude` and `calibrate_intensity` interpolate on `line` and `pixel`, they
  need a variant for the EOPF layout.
- The manifest is still read with ElementTree, so `eopf_metadata.build_stac_discovery`
  takes it as a path or file while the annotation is a dict from `esa_safe.parse_xml`.
  `parse_xml(..., "manifest")` with `strip_namespaces=True` decodes all the test
  products in ~4 ms with plain keys, lists for repeated fields except `frameSet/frame`
  (a list for WV only), ints for `missionDataTakeID` and orbit numbers as
  `[{"@type": "start", "$": ...}, ...]`. But `my-xfdu.xsd` was generated automatically
  long ago and is untested, so this is on hold.

## Plan

One PR with tests per step. Step 1 comes first, steps 2 to 9 are independent and each
adds converters to the step 1 registry, steps 10 and 11 come last, step 12 can be
done at any time.

1. Done: skeleton and test harness.
   - `eopf_product.open_datatree` reads each XML once and opens each measurement once.
     It builds the groups from the `EOPF_GROUPS` registry
     `{eopf_path: (group, opener)}`, one node per swath and burst, stacking
     polarisations along `polarization` except orbit and attitude.
   - `parse_eopf_metadata` is gone from `open_sentinel1_dataset`,
     `make_sentinel1_stac_item` is now `eopf_metadata.build_stac_discovery`.
   - `esa_safe.parse_xml` decodes a whole XML once, `esa_safe.get_tag` indexes it by
     path. The annotation is decoded once for `build_other_metadata` and
     `build_stac_discovery`, while the registry openers and `open_pol_dataset` still
     parse their XML at every call. New converters take the `parse_xml` dict and use
     `get_tag`.
   - `tests/test_30_eopf_product.py` compares each group with our target structure in
     `tests/data/eopf/S01SIWSLC_target.json`, the CPM 3.0 burst node next to it with our
     deliberate differences. Groups not converted yet are marked `PENDING`, each step
     removes the marks of its groups and updates the target where it differs from EOPF.
1. Done: node names, `eopf_product.make_product_name` tested on the examples above.
1. Done: orbit, attitude, doppler_centroid, `eopf_sentinel1.open_orbit`, `open_attitude`
   and `open_doppler_centroid` with quirks 2 and 3, the bases of the `sentinel1` openers.
   Quaternions and Doppler polynomials are float32 as in EOPF, also in the
   xarray-sentinel layout: the XML has 7 digits, float32 keeps them within 6e-8. All
   attitude variables are float32, where EOPF has float64 for the angular velocity and
   the angles: pitch, roll and yaw are derived from the quaternions.
1. Done: gcp, `eopf_sentinel1.open_gcp` with snake_case names, 2-D annotated times,
   quirk 1, and `line` and `pixel` as additional coordinates. The range dimension comes
   from `pixel` like in calibration: `ground_range` for GRD, where the annotated slant
   range times vary along azimuth by up to 3 µs. It is the base of
   `sentinel1.open_gcp_dataset`, so the xarray-sentinel GRD gcp uses `ground_range` too.
1. Done: calibration, noise_range, `eopf_sentinel1.open_calibration` and
   `open_noise_range` with snake_case names, range coordinate from `pixel` as
   `image_slant_range_time + pixel / range_sampling_rate` for SLC and none for GRD,
   quirk 10, `line` and `pixel` as additional coordinates.
   They need the annotation for the range coordinate while the `sentinel1` openers only
   get their own file, so these are EOPF only and the `sentinel1` openers keep their
   code.
1. Done: noise_azimuth, `eopf_sentinel1.open_noise_azimuth` with quirk 6, `line` as
   additional coordinate, the LUT as float32 and the first and last lines and samples as
   int32. `eopf_sentinel1.azimuth_time_coordinate` gives the azimuth time of any line,
   identical to the measurement grid. EOPF only like calibration, as it needs the
   annotation.
1. Done: antenna_pattern, and GRD coordinate_conversion. `eopf_product.ANNOTATION_GROUPS`
   holds the converters of the `parse_xml` annotation, a converter returns `None` when
   the product lacks the group. The GRD antenna patterns of different swaths are padded
   with NaN along `count`. `eopf_sentinel1.open_coordinate_conversion` is the base of
   `sentinel1.open_coordinate_conversion_dataset`, `eopf_sentinel1.open_antenna_pattern`
   is EOPF only.
1. Done: measurements, `eopf_product.split_measurements` splits TOPS SLC by burst with
   `crop_burst_dataset` on one lazy array per swath and polarisation, quirk 4. The
   variable is `slc` or `grd` with only `long_name`, `line` and `pixel` as additional
   coordinates and the CPM chunks. SM and GRD are one image. WV is not supported yet, as
   xarray-sentinel finds one annotation per WV swath instead of one per vignette.
1. Attributes, in four parts. `tests/data/eopf/S01SIWSLC_target_attrs.json` holds the
   key and type tree of the node attributes, the CPM 3.0 burst node with our deliberate
   differences, with `other_metadata` of one polarisation and its annotation sections as
   `dict` or `list` only, as their content depends on the IPF version.
   1. Done: node `stac_discovery`, `eopf_metadata.build_stac_discovery` following the
      CPM mapping keys `stac_discovery`, `stac_discovery_annotation` and
      `stac_discovery_annotation_manifest`, quirk 8. `geometry` is the node footprint
      interpolated from the GCPs, `sar:relative_burst` is set when the product has
      burst ids. The items validate against the declared STAC extensions.
   1. Done: root `other_metadata`, `{eopf_category: "eocontainer", title}` with
      `eopf_category` used by the CPM tools to recognise the container, and root
      `stac_discovery`, `build_stac_discovery` without the annotation: the product
      footprint and the manifest properties, no `assets` as the CPM ones are per
      variable short name and collide across nodes, and no `view` extension as the
      incidence angle comes from the annotation.
   1. Done: node `other_metadata`, `eopf_metadata.build_other_metadata` with
      `eopf_category`, `title`, `image_number`, `burst_timing` with the node's burst
      merged in, drop empty `swath_merging`, numeric lists instead of `$` strings,
      `t_0` as `t0`. `title` is the product type from the manifest, as the annotation
      mode of SM is the beam. We keep the CPM `DEPRECATED_ATTRS`.
   1. Done: node `processing_history`, `eopf_metadata.build_processing_history`, quirk
      9, entries keyed by output level from the resource roles and sorted by time, AUX
      resources as `adfs` and not walked. `open_datatree` adds the `xarray-sentinel`
      entry to the `Level-1 Product`.
1. Done: API and docs: `Sentinel1Backend.open_datatree` and
   `open_groups_as_dict`, README, this file.
1. Validation: convert one or two full SAFE products with CPM 3.0 in a throwaway
   environment (the test SAFEs lack the `support/*.xsd` the CPM needs), compare
   structure exactly and values within tolerance, list the deviations due to the
   quirks. Optionally open our Zarr output with `xarray-eopf`.
   - Done for GRD: `S1C_EW_GRDM_1SDH_20261020T070839_20261020T070915_009965_013DEA_057B`
     converted with `eopf` 3.0.0 has the same node and groups. The shared variables are
     equal or within float32 rounding, at most 5e-8 relative, except quirks 1, 2, 3, 6
     and 10. We add the `line`, `pixel` and `coordinate_conversion/degree` coordinates
     and store the attitude angles and angular velocity as float32. Same results for
     `S1C_EW_GRDM_1SDH_20261020T070234_20261020T070339_009965_013DEA_83FA`, whose CDSE
     COG product converts to the same values. CPM 3.0 fails on the COG products, as it
     cannot parse the `_COG` SAFE names. The same for
     `S1C_IW_GRDH_1SDV_20261022T051912_20261022T051937_009993_013EED_B8E3` and its COG,
     plus quirk 11.
   - Done for StripMap GRD:
     `S1C_S3_GRDH_1SDV_20261031T150107_20261031T150128_010130_014383_B806` has an empty
     `noiseAzimuthVectorList`, so neither EOPF nor we have `quality/noise_azimuth`.
     Same results as the EW GRDs plus quirk 11, the COG product converts to the same
     values.
   - Done for SLC: `S1C_IW_SLC__1SDV_20261022T051910_20261022T051938_009993_013EED_456A`
     has the same 28 nodes and groups and the same `slc` data in every burst. The shared
     variables are equal or within float32 rounding except quirks 1, 2, 3, 4, 6, 11 and
     12, with the same additions and dtypes as GRD.
   - Done for EW SLC: `S1C_EW_SLC__1SDH_20261020T070234_20261020T070340_009965_013DEA_0C2D`
     has the same 1249 nodes and groups, 104 bursts, and the same `slc` data in every
     burst. Same results as the IW SLC except quirk 11, the HH and HV labels are right.
   - Done for StripMap SLC:
     `S1C_S3_SLC__1SDV_20261031T150107_20261031T150128_010130_014383_2924` has the same 12
     nodes and groups and the same `slc` data, no `quality/noise_azimuth` as the StripMap
     GRD. The shared variables are equal or within float32 rounding except quirks 1, 2, 3
     and 11, with the same additions and dtypes as GRD.
   - Done again with `eopf` 3.1.0rc2 for the products of `benchmarks/config.toml`: the EW
     GRDM and SLC above, the IW
     `S1C_IW_GRDH_1SDV_20261029T051057_20261029T051122_010095_014269_71D7` and
     `S1C_IW_SLC__1SDV_20261029T051055_20261029T051123_010095_014269_D7D7`, and the
     StripMap `S1C_S4_GRDH_1SDV_20261026T014619_20261026T014639_010049_0140EB_A1E0` and
     `S1C_S4_SLC__1SDV_20261026T014619_20261026T014639_010049_0140EB_A046`. Same nodes,
     groups and measurement data, the same quirks, none fixed: quirk 11 is still there in
     all the VV and VH products. The StripMap S4 has no `quality/noise_azimuth`, as the
     S3. The noise azimuth lines and samples, the antenna pattern `count` and the Doppler
     `degree` are int32, where EOPF has float64 and int64. The COG products convert to
     the same values, CPM 3.1.0rc2 still fails on their names.
1. Parse once: decode each XML once and pass the result down.
   - Manifest: `build_stac_discovery` and `build_processing_history` take the parsed
     `ElementTree` root instead of the path, now `build_stac_discovery` parses the
     manifest again for every node.
   - Annotation, calibration and noise: `open_pol_dataset` and the `sentinel1`
     openers of calibration, noise, replicas and `azimuth_fm_rate` still decode the
     whole XML at every `parse_tag` or `parse_tag_as_list` call, the wrappers of the
     `eopf_sentinel1` bases call `parse_xml` once per call. Switch them to the
     `parse_xml` dict and `get_tag`.
   - Then `open_datatree` keeps the parsed dicts instead of `BytesIO`, the manifest
     keeps its `BytesIO` for `parse_manifest_sentinel1` until the manifest XSD
     decode in [Open points](#open-points) is settled.
