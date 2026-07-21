"""Filter / parameter cheatsheet returned by the ragic_filter_help tool."""

FILTER_HELP = """\
Ragic API filter cheatsheet
===========================

URL shape
---------
  GET https://{server}/{account}/{path}/{sheet_index}?api

Authentication
--------------
  Set RAGIC_SERVER, RAGIC_ACCOUNT, RAGIC_API_KEY as env vars. The server uses
  HTTP Basic with the API key.

`where` filter (used by ragic_list_records)
-------------------------------------------
Each item is an object: {"field_id": "1000001", "op": "eq", "value": "Acme"}

  field_id   The numeric field ID. Visible in Ragic > Design Mode > field
             properties. For system fields use:
               105 createDate
               106 owner
               108 createUser
               109 lastUpdate
               110 notifyUser
               111 locked
               112 starred

  op         One of:
               eq    equals (exact match)
               like  contains (substring)
               regex regex match
               gte   >=    lte   <=
               gt    >     lt    <
               eqeq  match by Ragic internal node id

  value      String. Leave empty ("") to match empty cells.
             Date format: yyyy/MM/dd or yyyy/MM/dd HH:mm:ss

  ⚠ Date gotcha: createDate (105) stores datetime with time (e.g.
    "2026/07/20 09:33:56"). Using `eq` with a bare date "2026/07/20"
    will miss — use `like` for substring match, or `gte`+`lte` for
    a date range. The CLI `--date`, `--since`, `--until` flags on
    list-records handle this automatically.

Boolean logic between conditions
--------------------------------
  Same field, multiple eq/like/regex      ->  OR
  Same field, gte + lte (or gt + lt)      ->  AND (range)
  Different fields, multiple conditions   ->  AND

Sorting & paging
----------------
  order   "field_id,DESC" or "field_id,ASC"
  limit   default 100 in this MCP (Ragic default is 1000)
  offset  rows to skip

Output shape
------------
  naming   "FNAME" -> JSON keys are field names (default)
           "EID"   -> JSON keys are field IDs
  listing  true to return listing-page fields only
  subtables=False to drop subtable arrays

Write-side parameters
---------------------
  doFormula        recompute formulas after write (default true)
  doDefaultValue   load defaults for unspecified fields (create: true, update: false)
  doLinkLoad       "true" / "first" to run link-and-load
  doWorkflow       false to skip workflow on write
  doValidation     true to enforce field validation
  checkLock        true to block writes on locked records (update default: true)
  notification     false to suppress emails

Subtable write format (inside `fields` body)
--------------------------------------------
  "_subtable_<fieldId>": {
      "-1": {"<colFieldId>": "value", ...},   # negative key = new row
      "5":  {"<colFieldId>": "value"}         # positive key = edit row 5
  }
  Delete subtable rows: "_DELSUB_<fieldId>": [3, 5]

Rate limits
-----------
  Queue cap 50 in-flight; sustained >5 req/sec triggers manual review.
"""
