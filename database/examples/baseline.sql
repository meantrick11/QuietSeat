-- QuietSeat 演示数据基线汇总与 A05 只读检查。
-- 在已写入 M2.1 基础数据与 M2.2 历史预约的 quietseat_test 中执行：
-- psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -d quietseat_test -f database/examples/baseline.sql
-- 生成参数：种子 20261225、基准日期 2026-12-25、基准时刻 14:00（Asia/Shanghai）。
-- 本脚本仅包含只读 SELECT、只读 CTE 模拟与 psql 输出命令，不导入、不写入、不清库，可安全重复执行。
\set ON_ERROR_STOP on

\echo '== 1. 按房间统计 =='
SELECT r.id AS room_id,
       r.name AS room,
       r.building,
       r.floor,
       count(DISTINCT s.id) AS seats,
       count(DISTINCT s.id) FILTER (WHERE s.status = 'ACTIVE') AS active_seats,
       count(DISTINCT s.id) FILTER (WHERE s.status = 'MAINTENANCE') AS maintenance_seats,
       count(rs.id) AS reservations,
       count(*) FILTER (WHERE rs.status = 'COMPLETED') AS completed,
       count(*) FILTER (WHERE rs.status = 'CANCELLED') AS cancelled,
       count(*) FILTER (WHERE rs.status = 'NO_SHOW') AS no_show,
       count(*) FILTER (WHERE rs.status = 'BOOKED') AS booked,
       count(*) FILTER (WHERE rs.status = 'CHECKED_IN') AS checked_in
FROM study_rooms r
LEFT JOIN seats s ON s.room_id = r.id
LEFT JOIN reservations rs ON rs.seat_id = s.id
GROUP BY r.id, r.name, r.building, r.floor
ORDER BY r.id;

\echo '== 2. 各表行数 =='
SELECT table_name, row_count
FROM (
    SELECT 1 AS ord, 'users' AS table_name, count(*) AS row_count FROM users
    UNION ALL SELECT 2, 'study_rooms', count(*) FROM study_rooms
    UNION ALL SELECT 3, 'seats', count(*) FROM seats
    UNION ALL SELECT 4, 'room_schedules', count(*) FROM room_schedules
    UNION ALL SELECT 5, 'room_closures', count(*) FROM room_closures
    UNION ALL SELECT 6, 'reservations', count(*) FROM reservations
    UNION ALL SELECT 7, 'violations', count(*) FROM violations
    UNION ALL SELECT 8, 'audit_logs', count(*) FROM audit_logs
    UNION ALL SELECT 9, 'sessions', count(*) FROM sessions
) counts
ORDER BY ord;

\echo '== 3. 账号与座位状态 =='
SELECT metric, value
FROM (
    SELECT 1 AS ord, 'accounts_total' AS metric, count(*)::text AS value FROM users
    UNION ALL SELECT 2, 'students', count(*)::text FROM users WHERE role = 'STUDENT'
    UNION ALL SELECT 3, 'admins', count(*)::text FROM users WHERE role = 'ADMIN'
    UNION ALL SELECT 4, 'active_students', count(*)::text FROM users WHERE role = 'STUDENT' AND status = 'ACTIVE'
    UNION ALL SELECT 5, 'restricted_users', count(*)::text FROM users WHERE restricted_until IS NOT NULL
    UNION ALL SELECT 6, 'seats_active', count(*)::text FROM seats WHERE status = 'ACTIVE'
    UNION ALL SELECT 7, 'seats_maintenance', count(*)::text FROM seats WHERE status = 'MAINTENANCE'
    UNION ALL SELECT 8, 'seats_disabled', count(*)::text FROM seats WHERE status = 'DISABLED'
) metrics
ORDER BY ord;

\echo '== 4. 预约状态分布 =='
SELECT status, count(*) AS reservations
FROM reservations
GROUP BY status
ORDER BY status;

\echo '== 5. 违约记录一致性 =='
SELECT (SELECT count(*) FROM reservations WHERE status = 'NO_SHOW') AS no_show_reservations,
       (SELECT count(*) FROM violations) AS violations,
       (SELECT count(DISTINCT reservation_id) FROM violations) AS unique_reservation_refs,
       (SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id WHERE r.status <> 'NO_SHOW') AS non_no_show_links,
       (SELECT count(*) FROM violations WHERE type <> 'NO_SHOW') AS wrong_type,
       (SELECT count(*) FROM reservations r WHERE r.status = 'NO_SHOW'
           AND NOT EXISTS (SELECT 1 FROM violations v WHERE v.reservation_id = r.id)) AS missing_violations,
       (SELECT count(*) FROM (
           SELECT reservation_id FROM violations GROUP BY reservation_id HAVING count(*) > 1
       ) d) AS duplicate_violations,
       (SELECT count(*) FROM violations v LEFT JOIN reservations r ON r.id = v.reservation_id WHERE r.id IS NULL) AS orphan_violations;

\echo '== 6. 孤儿引用检查 =='
SELECT reference, orphans
FROM (
    SELECT 1 AS ord, 'reservations.user_id' AS reference, count(*) AS orphans
    FROM reservations r LEFT JOIN users u ON u.id = r.user_id WHERE u.id IS NULL
    UNION ALL SELECT 2, 'reservations.seat_id', count(*)
    FROM reservations r LEFT JOIN seats s ON s.id = r.seat_id WHERE s.id IS NULL
    UNION ALL SELECT 3, 'violations.reservation_id', count(*)
    FROM violations v LEFT JOIN reservations r ON r.id = v.reservation_id WHERE r.id IS NULL
    UNION ALL SELECT 4, 'seats.room_id', count(*)
    FROM seats s LEFT JOIN study_rooms r ON r.id = s.room_id WHERE r.id IS NULL
    UNION ALL SELECT 5, 'room_schedules.room_id', count(*)
    FROM room_schedules rs LEFT JOIN study_rooms r ON r.id = rs.room_id WHERE r.id IS NULL
    UNION ALL SELECT 6, 'room_closures.room_id', count(*)
    FROM room_closures rc LEFT JOIN study_rooms r ON r.id = rc.room_id WHERE r.id IS NULL
    UNION ALL SELECT 7, 'sessions.user_id', count(*)
    FROM sessions se LEFT JOIN users u ON u.id = se.user_id WHERE u.id IS NULL
    UNION ALL SELECT 8, 'audit_logs.operator_id', count(*)
    FROM audit_logs a LEFT JOIN users u ON u.id = a.operator_id WHERE a.operator_id IS NOT NULL AND u.id IS NULL
) checks
ORDER BY ord;

\echo '== 7. 有效重叠自连接检查（BOOKED 与 CHECKED_IN，R04 左闭右开）=='
SELECT scope, overlap_pairs
FROM (
    SELECT 1 AS ord, 'user_overlaps' AS scope, count(*) AS overlap_pairs
    FROM reservations a
    JOIN reservations b
      ON a.user_id = b.user_id
     AND a.id < b.id
     AND a.status IN ('BOOKED', 'CHECKED_IN')
     AND b.status IN ('BOOKED', 'CHECKED_IN')
     AND a.start_time < b.end_time
     AND b.start_time < a.end_time
    UNION ALL
    SELECT 2, 'seat_overlaps', count(*)
    FROM reservations a
    JOIN reservations b
      ON a.seat_id = b.seat_id
     AND a.id < b.id
     AND a.status IN ('BOOKED', 'CHECKED_IN')
     AND b.status IN ('BOOKED', 'CHECKED_IN')
     AND a.start_time < b.end_time
     AND b.start_time < a.end_time
) checks
ORDER BY ord;

\echo '== 8. A05 汇总判定 =='
WITH metrics AS (
    SELECT
        (SELECT count(*) FROM study_rooms) AS rooms,
        (SELECT count(*) FROM seats) AS seats,
        (SELECT count(*) FROM seats WHERE status = 'MAINTENANCE') AS maintenance_seats,
        (SELECT count(*) FROM users) AS accounts,
        (SELECT count(*) FROM users WHERE role = 'STUDENT') AS students,
        (SELECT count(*) FROM users WHERE role = 'ADMIN') AS admins,
        (SELECT count(*) FROM reservations) AS reservations,
        (SELECT count(*) FROM reservations WHERE status = 'COMPLETED') AS completed,
        (SELECT count(*) FROM reservations WHERE status = 'CANCELLED') AS cancelled,
        (SELECT count(*) FROM reservations WHERE status = 'NO_SHOW') AS no_show,
        (SELECT count(*) FROM reservations WHERE status = 'BOOKED') AS booked,
        (SELECT count(*) FROM reservations WHERE status = 'CHECKED_IN') AS checked_in,
        (SELECT count(*) FROM violations) AS violations
), violation_checks AS (
    SELECT
        (SELECT count(*) FROM reservations WHERE status = 'NO_SHOW') AS no_show_reservations,
        (SELECT count(*) FROM violations) AS violations,
        (SELECT count(DISTINCT reservation_id) FROM violations) AS unique_refs,
        (SELECT count(*) FROM violations v JOIN reservations r ON r.id = v.reservation_id WHERE r.status <> 'NO_SHOW') AS non_no_show_links,
        (SELECT count(*) FROM violations WHERE type <> 'NO_SHOW') AS wrong_type,
        (SELECT count(*) FROM reservations r WHERE r.status = 'NO_SHOW'
            AND NOT EXISTS (SELECT 1 FROM violations v WHERE v.reservation_id = r.id)) AS missing_violations,
        (SELECT count(*) FROM (
            SELECT reservation_id FROM violations GROUP BY reservation_id HAVING count(*) > 1
        ) d) AS duplicate_violations,
        (SELECT count(*) FROM violations v LEFT JOIN reservations r ON r.id = v.reservation_id WHERE r.id IS NULL) AS orphan_violations
), orphans AS (
    SELECT (SELECT count(*) FROM reservations r LEFT JOIN users u ON u.id = r.user_id WHERE u.id IS NULL)
         + (SELECT count(*) FROM reservations r LEFT JOIN seats s ON s.id = r.seat_id WHERE s.id IS NULL)
         + (SELECT count(*) FROM violations v LEFT JOIN reservations r ON r.id = v.reservation_id WHERE r.id IS NULL)
         + (SELECT count(*) FROM seats s LEFT JOIN study_rooms r ON r.id = s.room_id WHERE r.id IS NULL)
         + (SELECT count(*) FROM room_schedules rs LEFT JOIN study_rooms r ON r.id = rs.room_id WHERE r.id IS NULL)
         + (SELECT count(*) FROM room_closures rc LEFT JOIN study_rooms r ON r.id = rc.room_id WHERE r.id IS NULL)
         + (SELECT count(*) FROM sessions se LEFT JOIN users u ON u.id = se.user_id WHERE u.id IS NULL)
         + (SELECT count(*) FROM audit_logs a LEFT JOIN users u ON u.id = a.operator_id WHERE a.operator_id IS NOT NULL AND u.id IS NULL)
           AS total
), conflict_checks AS (
    SELECT (SELECT count(*) FROM reservations a JOIN reservations b
              ON a.user_id = b.user_id AND a.id < b.id
             AND a.status IN ('BOOKED', 'CHECKED_IN') AND b.status IN ('BOOKED', 'CHECKED_IN')
             AND a.start_time < b.end_time AND b.start_time < a.end_time)
         + (SELECT count(*) FROM reservations a JOIN reservations b
              ON a.seat_id = b.seat_id AND a.id < b.id
             AND a.status IN ('BOOKED', 'CHECKED_IN') AND b.status IN ('BOOKED', 'CHECKED_IN')
             AND a.start_time < b.end_time AND b.start_time < a.end_time)
           AS total
)
SELECT m.rooms, m.seats, m.maintenance_seats, m.accounts, m.students, m.admins,
       m.reservations, m.completed, m.cancelled, m.no_show, m.booked, m.checked_in,
       m.violations, vc.no_show_reservations, vc.unique_refs, vc.missing_violations,
       vc.duplicate_violations, vc.non_no_show_links, vc.wrong_type, vc.orphan_violations,
       o.total AS orphan_total, c.total AS effective_overlap_total,
       CASE WHEN m.rooms = 5 AND m.seats = 216 AND m.maintenance_seats = 4
                 AND m.accounts = 302 AND m.students = 300 AND m.admins = 2
                 AND m.reservations = 10000 AND m.completed = 8000 AND m.cancelled = 800
                 AND m.no_show = 800 AND m.booked = 300 AND m.checked_in = 100
                 AND m.violations = 800
                 AND vc.no_show_reservations = vc.violations
                 AND vc.unique_refs = vc.violations
                 AND vc.missing_violations = 0
                 AND vc.duplicate_violations = 0
                 AND vc.non_no_show_links = 0
                 AND vc.wrong_type = 0
                 AND vc.orphan_violations = 0
                 AND o.total = 0 AND c.total = 0
            THEN 'PASS' ELSE 'FAIL' END AS a05
FROM metrics m, violation_checks vc, orphans o, conflict_checks c;

\echo '== 9. 异常判定验证（只读 CTE 模拟，不访问或修改真实数据）=='
WITH
scenarios AS (
    SELECT ord, scenario, expected
    FROM (VALUES
        (1, 'normal', 'PASS'),
        (2, 'violation_count_mismatch', 'FAIL'),
        (3, 'violation_link_error', 'FAIL'),
        (4, 'orphan_reference', 'FAIL'),
        (5, 'effective_overlap', 'FAIL')
    ) AS s(ord, scenario, expected)
),
sim_rooms AS (
    SELECT s.ord AS scenario_ord, g AS id
    FROM scenarios s
    CROSS JOIN generate_series(1, 5) AS g
),
sim_seats AS (
    SELECT s.ord AS scenario_ord,
           g AS id,
           1 + ((g - 1) % 5) AS room_id,
           CASE WHEN g > 212 THEN 'MAINTENANCE' ELSE 'ACTIVE' END AS status
    FROM scenarios s
    CROSS JOIN generate_series(1, 216) AS g
),
sim_users AS (
    SELECT s.ord AS scenario_ord,
           g AS id,
           CASE WHEN g <= 300 THEN 'STUDENT' ELSE 'ADMIN' END AS role
    FROM scenarios s
    CROSS JOIN generate_series(1, 302) AS g
),
sim_room_schedules AS (
    SELECT scenario_ord, id AS room_id FROM sim_rooms WHERE false
),
sim_room_closures AS (
    SELECT scenario_ord, id AS room_id FROM sim_rooms WHERE false
),
sim_reservations_base AS (
    SELECT s.ord AS scenario_ord,
           g AS id,
           CASE
               WHEN g <= 8000 THEN 'COMPLETED'
               WHEN g <= 8800 THEN 'CANCELLED'
               WHEN g <= 9600 THEN 'NO_SHOW'
               WHEN g <= 9900 THEN 'BOOKED'
               ELSE 'CHECKED_IN'
           END AS status,
           CASE
               WHEN g <= 9600 THEN 1 + ((g - 1) % 302)
               WHEN g <= 9816 THEN g - 9600
               WHEN g <= 9902 THEN 216 + (g - 9816)
               ELSE (g - 9816) - 86
           END AS user_id,
           CASE
               WHEN g <= 9600 THEN 1 + ((g - 1) % 216)
               WHEN g <= 9816 THEN g - 9600
               ELSE g - 9816
           END AS seat_id,
           CASE
               WHEN g BETWEEN 9601 AND 9816 THEN TIMESTAMPTZ '2026-01-01 08:00:00+08'
               ELSE TIMESTAMPTZ '2026-01-02 08:00:00+08'
           END AS start_time
    FROM scenarios s
    CROSS JOIN generate_series(1, 10000) AS g
),
sim_reservations AS (
    SELECT scenario_ord,
           id,
           status,
           CASE WHEN scenario_ord = 5 AND id = 9602 THEN 1 ELSE user_id END AS user_id,
           CASE
               WHEN scenario_ord = 5 AND id = 9602 THEN 1
               WHEN scenario_ord = 4 AND id = 1 THEN 999
               ELSE seat_id
           END AS seat_id,
           start_time,
           start_time + INTERVAL '1 hour' AS end_time
    FROM sim_reservations_base
),
sim_effective AS (
    SELECT scenario_ord, id, user_id, seat_id, start_time, end_time
    FROM sim_reservations
    WHERE status IN ('BOOKED', 'CHECKED_IN')
),
sim_violations_base AS (
    SELECT s.ord AS scenario_ord, g AS violation_id, 8800 + g AS reservation_id
    FROM scenarios s
    CROSS JOIN generate_series(1, 800) AS g
),
sim_violations AS (
    SELECT scenario_ord,
           violation_id,
           CASE
               WHEN scenario_ord = 3 AND violation_id = 1 THEN 1
               WHEN scenario_ord = 3 AND violation_id = 2 THEN 8803
               ELSE reservation_id
           END AS reservation_id,
           CASE WHEN scenario_ord = 3 AND violation_id = 1 THEN 'OTHER' ELSE 'NO_SHOW' END AS type
    FROM sim_violations_base
    WHERE NOT (scenario_ord = 2 AND violation_id = 800)
),
sim_sessions AS (
    SELECT s.ord AS scenario_ord, 1 AS id,
           CASE WHEN s.ord = 4 THEN 999 ELSE 1 END AS user_id
    FROM scenarios s
),
sim_audit_logs AS (
    SELECT s.ord AS scenario_ord, 1 AS id,
           CASE WHEN s.ord = 4 THEN 999 ELSE 1 END AS operator_id
    FROM scenarios s
    UNION ALL
    SELECT s.ord, 2, NULL::bigint FROM scenarios s
),
metrics AS (
    SELECT s.ord AS scenario_ord,
           s.scenario,
           s.expected,
           (SELECT count(*) FROM sim_rooms r WHERE r.scenario_ord = s.ord) AS rooms,
           (SELECT count(*) FROM sim_seats se WHERE se.scenario_ord = s.ord) AS seats,
           (SELECT count(*) FROM sim_seats se WHERE se.scenario_ord = s.ord AND se.status = 'MAINTENANCE') AS maintenance_seats,
           (SELECT count(*) FROM sim_users u WHERE u.scenario_ord = s.ord) AS accounts,
           (SELECT count(*) FROM sim_users u WHERE u.scenario_ord = s.ord AND u.role = 'STUDENT') AS students,
           (SELECT count(*) FROM sim_users u WHERE u.scenario_ord = s.ord AND u.role = 'ADMIN') AS admins,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord) AS reservations,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'COMPLETED') AS completed,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'CANCELLED') AS cancelled,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'NO_SHOW') AS no_show,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'BOOKED') AS booked,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'CHECKED_IN') AS checked_in,
           (SELECT count(*) FROM sim_violations v WHERE v.scenario_ord = s.ord) AS violations,
           (SELECT count(DISTINCT v.reservation_id) FROM sim_violations v WHERE v.scenario_ord = s.ord) AS unique_refs,
           (SELECT count(*) FROM sim_violations v JOIN sim_reservations r
              ON r.scenario_ord = v.scenario_ord AND r.id = v.reservation_id
             WHERE v.scenario_ord = s.ord AND r.status <> 'NO_SHOW') AS non_no_show_links,
           (SELECT count(*) FROM sim_violations v WHERE v.scenario_ord = s.ord AND v.type <> 'NO_SHOW') AS wrong_type,
           (SELECT count(*) FROM sim_reservations r WHERE r.scenario_ord = s.ord AND r.status = 'NO_SHOW'
              AND NOT EXISTS (SELECT 1 FROM sim_violations v
                              WHERE v.scenario_ord = r.scenario_ord AND v.reservation_id = r.id)) AS missing_violations,
           (SELECT count(*) FROM (
                SELECT v.reservation_id FROM sim_violations v
                WHERE v.scenario_ord = s.ord
                GROUP BY v.reservation_id HAVING count(*) > 1
            ) d) AS duplicate_violations,
           (SELECT count(*) FROM sim_violations v
              LEFT JOIN sim_reservations r ON r.scenario_ord = v.scenario_ord AND r.id = v.reservation_id
             WHERE v.scenario_ord = s.ord AND r.id IS NULL) AS orphan_violations,
           (
               (SELECT count(*) FROM sim_reservations r
                  LEFT JOIN sim_users u ON u.id = r.user_id
                 WHERE r.scenario_ord = s.ord AND u.id IS NULL)
             + (SELECT count(*) FROM sim_reservations r
                  LEFT JOIN sim_seats se ON se.id = r.seat_id
                 WHERE r.scenario_ord = s.ord AND se.id IS NULL)
             + (SELECT count(*) FROM sim_violations v
                  LEFT JOIN sim_reservations r ON r.scenario_ord = v.scenario_ord AND r.id = v.reservation_id
                 WHERE v.scenario_ord = s.ord AND r.id IS NULL)
             + (SELECT count(*) FROM sim_seats se
                  LEFT JOIN sim_rooms r ON r.id = se.room_id
                 WHERE se.scenario_ord = s.ord AND r.id IS NULL)
             + (SELECT count(*) FROM sim_room_schedules rs
                  LEFT JOIN sim_rooms r ON r.scenario_ord = rs.scenario_ord AND r.id = rs.room_id
                 WHERE rs.scenario_ord = s.ord AND r.id IS NULL)
             + (SELECT count(*) FROM sim_room_closures rc
                  LEFT JOIN sim_rooms r ON r.scenario_ord = rc.scenario_ord AND r.id = rc.room_id
                 WHERE rc.scenario_ord = s.ord AND r.id IS NULL)
             + (SELECT count(*) FROM sim_sessions ss
                  LEFT JOIN sim_users u ON u.id = ss.user_id
                 WHERE ss.scenario_ord = s.ord AND u.id IS NULL)
             + (SELECT count(*) FROM sim_audit_logs al
                  LEFT JOIN sim_users u ON u.id = al.operator_id
                 WHERE al.scenario_ord = s.ord AND al.operator_id IS NOT NULL AND u.id IS NULL)
           ) AS orphan_total,
           (
               (SELECT count(*) FROM sim_effective a JOIN sim_effective b
                  ON b.scenario_ord = a.scenario_ord AND b.id > a.id
                 AND a.user_id = b.user_id
                 AND a.start_time < b.end_time AND b.start_time < a.end_time
                WHERE a.scenario_ord = s.ord)
             + (SELECT count(*) FROM sim_effective a JOIN sim_effective b
                  ON b.scenario_ord = a.scenario_ord AND b.id > a.id
                 AND a.seat_id = b.seat_id
                 AND a.start_time < b.end_time AND b.start_time < a.end_time
                WHERE a.scenario_ord = s.ord)
           ) AS effective_overlap_total
    FROM scenarios s
),
verdicts AS (
    SELECT m.*,
           CASE WHEN m.rooms = 5 AND m.seats = 216 AND m.maintenance_seats = 4
                     AND m.accounts = 302 AND m.students = 300 AND m.admins = 2
                     AND m.reservations = 10000 AND m.completed = 8000 AND m.cancelled = 800
                     AND m.no_show = 800 AND m.booked = 300 AND m.checked_in = 100
                     AND m.violations = 800
                     AND m.no_show = m.violations
                     AND m.unique_refs = m.violations
                     AND m.missing_violations = 0
                     AND m.duplicate_violations = 0
                     AND m.non_no_show_links = 0
                     AND m.wrong_type = 0
                     AND m.orphan_violations = 0
                     AND m.orphan_total = 0
                     AND m.effective_overlap_total = 0
                THEN 'PASS' ELSE 'FAIL' END AS actual
    FROM metrics m
)
SELECT scenario, expected, actual, (expected = actual) AS matches_expected,
       no_show, violations, unique_refs, missing_violations, duplicate_violations,
       non_no_show_links, wrong_type, orphan_total, effective_overlap_total
FROM verdicts
ORDER BY scenario_ord;
