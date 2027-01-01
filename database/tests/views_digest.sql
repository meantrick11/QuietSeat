-- M7.1 只读对象定义与数据内容稳定摘要。仅输出名称、计数与摘要，不输出记录内容。
\set ON_ERROR_STOP on
\pset format unaligned
\pset tuples_only on
\pset fieldsep '|'

SET search_path = public;
SET TimeZone = 'UTC';
SET DateStyle = 'ISO, MDY';
SET IntervalStyle = 'postgres';
SET bytea_output = 'hex';
SET client_min_messages = warning;

\echo STABLE_BEGIN
WITH sections(section, item_count, sha256) AS (
    SELECT 'existing_tables', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, c.relpersistence::text, c.relrowsecurity, c.relforcerowsecurity,
                         coalesce(c.reloptions::text, '')) AS line
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
    ) s
    UNION ALL
    SELECT 'existing_columns', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, a.attnum, a.attname,
                         format_type(a.atttypid, a.atttypmod), a.attnotnull,
                         a.attidentity::text, a.attgenerated::text,
                         coalesce(pg_get_expr(d.adbin, d.adrelid), ''),
                         CASE WHEN a.attcollation = 0 THEN ''
                              ELSE a.attcollation::regcollation::text END) AS line
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND a.attnum > 0 AND NOT a.attisdropped
    ) s
    UNION ALL
    SELECT 'existing_constraints', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, con.conname, con.contype::text,
                         pg_get_constraintdef(con.oid)) AS line
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
    ) s
    UNION ALL
    SELECT 'existing_indexes', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, ic.relname, pg_get_indexdef(i.indexrelid)) AS line
        FROM pg_index i
        JOIN pg_class ic ON ic.oid = i.indexrelid
        JOIN pg_class c ON c.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
    ) s
    UNION ALL
    SELECT 'existing_triggers', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, t.tgname, pg_get_triggerdef(t.oid)) AS line
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND NOT t.tgisinternal
    ) s
    UNION ALL
    SELECT 'existing_functions', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', p.proname, pg_get_function_identity_arguments(p.oid),
                         p.prokind::text, pg_get_functiondef(p.oid)) AS line
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
    ) s
    UNION ALL
    SELECT 'existing_sequences', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, format_type(seq.seqtypid, NULL),
                         seq.seqstart, seq.seqincrement, seq.seqmin, seq.seqmax,
                         seq.seqcache, seq.seqcycle) AS line
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_sequence seq ON seq.seqrelid = c.oid
        WHERE n.nspname = 'public' AND c.relkind = 'S'
    ) s
    UNION ALL
    SELECT 'existing_views_excluding_new', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname, pg_get_viewdef(c.oid, true)) AS line
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'v'
          AND c.relname NOT IN ('v_reservation_details', 'v_room_capacity',
                                'v_user_study_stats', 'v_daily_room_stats')
    ) s
    UNION ALL
    SELECT 'allowed_new_formal_views', count(*),
           encode(sha256(convert_to(coalesce(string_agg(line, E'\n' ORDER BY line), ''), 'UTF8')), 'hex')
    FROM (
        SELECT concat_ws('|', c.relname,
                         (SELECT string_agg(concat_ws(':', a.attnum, a.attname,
                                                      format_type(a.atttypid, a.atttypmod)),
                                            ',' ORDER BY a.attnum)
                          FROM pg_attribute a
                          WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped),
                         pg_get_viewdef(c.oid, true)) AS line
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'v'
          AND c.relname IN ('v_reservation_details', 'v_room_capacity',
                            'v_user_study_stats', 'v_daily_room_stats')
    ) s
    UNION ALL
    SELECT 'data_users', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM users t) s
    UNION ALL
    SELECT 'data_study_rooms', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM study_rooms t) s
    UNION ALL
    SELECT 'data_seats', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM seats t) s
    UNION ALL
    SELECT 'data_room_schedules', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM room_schedules t) s
    UNION ALL
    SELECT 'data_room_closures', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM room_closures t) s
    UNION ALL
    SELECT 'data_reservations', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM reservations t) s
    UNION ALL
    SELECT 'data_violations', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM violations t) s
    UNION ALL
    SELECT 'data_audit_logs', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM audit_logs t) s
    UNION ALL
    SELECT 'data_sessions', count(*),
           encode(sha256(convert_to(coalesce(string_agg(h, '|' ORDER BY h), ''), 'UTF8')), 'hex')
    FROM (SELECT encode(sha256(convert_to(row_to_json(t)::text, 'UTF8')), 'hex') AS h FROM sessions t) s
)
SELECT section, item_count, sha256 FROM sections ORDER BY section;
\echo STABLE_END

\echo ALLOWED_SEQUENCE_VALUES_BEGIN
SELECT concat_ws('|', 'allowed_sequence_value', c.relname,
                 coalesce(s.last_value::text, '<null>'))
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_sequences s ON s.schemaname = 'public' AND s.sequencename = c.relname
WHERE n.nspname = 'public' AND c.relkind = 'S'
ORDER BY c.relname;
\echo ALLOWED_SEQUENCE_VALUES_END
