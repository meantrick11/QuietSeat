-- 只读核验。期望 btree_gist 扩展 1 行、9 张表、reservations 的两条命名排斥约束，缺失项查询均返回 0 行。
SELECT extname, extversion FROM pg_extension WHERE extname = 'btree_gist';

SELECT table_name FROM information_schema.tables
WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'
ORDER BY table_name;

WITH expected(table_name) AS (
    VALUES ('users'), ('study_rooms'), ('seats'), ('room_schedules'), ('room_closures'),
           ('reservations'), ('violations'), ('audit_logs'), ('sessions')
)
SELECT expected.table_name AS missing_table
FROM expected
WHERE NOT EXISTS (
    SELECT 1 FROM information_schema.tables t
    WHERE t.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
      AND t.table_name = expected.table_name
);

SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
WHERE conrelid = 'reservations'::regclass AND contype = 'x'
ORDER BY conname;

WITH expected(conname) AS (
    VALUES ('exclude_seat_time_overlap'), ('exclude_user_time_overlap')
)
SELECT expected.conname AS missing_constraint
FROM expected
WHERE NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    WHERE c.conrelid = 'reservations'::regclass AND c.contype = 'x'
      AND c.conname = expected.conname
);
