-- 只读核验。期望返回 9 张表和两条排斥约束。
SELECT table_name FROM information_schema.tables
WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'
ORDER BY table_name;

SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
WHERE conrelid = 'reservations'::regclass AND contype = 'x'
ORDER BY conname;
