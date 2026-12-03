-- Audit 1.2: the report list carries the package outcome, not only passed.
-- Deploy-time DDL for a DML-only runtime role, the same way as 001.
-- Pilot default still applies the same ALTER at boot when AEROBIM_POSTGRES_APPLY_DDL
-- is unset or true. Set AEROBIM_POSTGRES_APPLY_DDL=0 only after this file has run.
-- Rows indexed before this column existed keep a NULL outcome; the list shows them
-- as reports of the earlier format.

ALTER TABLE reports ADD COLUMN IF NOT EXISTS outcome VARCHAR(32);
