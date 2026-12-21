# Bundled data

`us_zips.csv.gz` — one row per US ZIP code (centroid, land area, city, county, metro, population,
households, median income, median home value). Population is filled for ~99.6% of ZIPs, income and
home value for ~92% (Census ACS 5-year 2023 bulk tables, merged with `scripts/add_acs_income.py`).
Rebuild with `scripts/build_zip_data.py`, then `scripts/add_acs_income.py`.

Attribution (required by CC BY 4.0):

> ZIP data from [Ready APIs curated-us-zips](https://github.com/ReadyAPIs-com/curated-us-zips),
> sourced from U.S. Census Bureau (ACS 5-year 2022, Gazetteer), USPS, and SimpleMaps. Licensed CC BY 4.0.
> Median household income and home value: U.S. Census Bureau, ACS 5-year 2023 (public domain).
> Land area from the U.S. Census Bureau ZCTA Gazetteer (public domain).

`zip_housing.csv.gz` — homes per ZIP: total homes, occupied homes, % lived in by the owner, % detached
single-family houses, % built before 1980, median year built, median home value (33,772 ZIPs).
`zip_places.csv.gz` — which cities / towns / communities cover each ZIP and how much of its land
(70,086 rows for 33,791 ZIPs; "outside towns" = the part outside any place).
Both power the area picker and the money score (`leadengine/geo/housing.py`). Rebuild with
`scripts/build_zip_extras.py --cache <folder>` (downloads the public files below, no key needed).

> Housing: U.S. Census Bureau, American Community Survey 5-year 2020–2024, tables B25003, B25024,
> B25034, B25035, B25077 (table-based summary file, public domain).
> Cities / towns per ZIP: U.S. Census Bureau, 2020 ZCTA to Place relationship file (public domain).

## postal_world.csv.gz (Phase 7)
Postal codes for the United Kingdom (outward codes), Canada (FSAs), Australia and Germany, built by
`scripts/build_postal_data.py` from the GeoNames postal-code files (https://www.geonames.org/, Creative Commons
Attribution licence, commercial use allowed). One row per code: the average of the GeoNames points, the 2 most common
place names, region and county.
