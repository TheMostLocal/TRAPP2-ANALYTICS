-- z224 (12-18): the regime_snapshots trigger function had no fixed search_path (security advisor WARN
-- function_search_path_mutable). Applied to the PORT+ANALYTICS project 2026-12-18.
alter function public._derive_regime_cols() set search_path = public, pg_temp;
