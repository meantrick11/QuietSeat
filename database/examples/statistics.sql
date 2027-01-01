-- M7.2 只读统计示例。psql 参数由调用者传入，应用改用 psycopg 绑定参数。
-- 示例：psql -v d1=2026-12-30 -v d2=2026-12-30 -v rid=0 -v uid=1 -v at=2026-12-30T15:30:00+08:00 -f database/examples/statistics.sql
-- rid=0 表示全部空间，仅用于本示例；uid 来自会话，at 由服务端或固定测试时钟提供。
-- 所有区间均为上海自然日，全部查询共用同一 REPEATABLE READ READ ONLY 快照。
\set ON_ERROR_STOP on
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

\echo '=== Q1 当前上座率 ==='
WITH t AS (
    SELECT :'at'::timestamptz AS ts,
           (:'at'::timestamptz AT TIME ZONE 'Asia/Shanghai') AS local_ts
), opened AS (
    SELECT c.room_id, c.active_seats, t.ts
    FROM v_room_capacity c
    CROSS JOIN t
    JOIN room_schedules w
      ON w.room_id = c.room_id
     AND w.weekday = extract(isodow FROM t.local_ts)
    WHERE c.room_status = 'ACTIVE'
      AND (:'rid'::bigint = 0 OR c.room_id = :'rid'::bigint)
      AND w.open_time <= t.local_ts::time
      AND t.local_ts::time < w.close_time
      AND NOT EXISTS (
          SELECT 1 FROM room_closures x
          WHERE x.room_id = c.room_id
            AND x.start_time <= t.ts AND t.ts < x.end_time
      )
), per_room AS (
    SELECT o.room_id, o.active_seats,
           (
               SELECT count(DISTINCT d.seat_id)
               FROM v_reservation_details d
               JOIN seats s ON s.id = d.seat_id
               WHERE d.room_id = o.room_id
                 AND s.status = 'ACTIVE'
                 AND d.status = 'CHECKED_IN'
                 AND greatest(d.start_time, d.check_in_time) <= o.ts
                 AND o.ts < d.end_time
           ) AS occupied
    FROM opened o
), totals AS (
    SELECT coalesce(sum(occupied), 0)::bigint AS occupied,
           coalesce(sum(active_seats), 0)::bigint AS capacity
    FROM per_room
)
SELECT occupied, capacity,
       occupied::numeric / nullif(capacity, 0) AS occupancy_rate
FROM totals;

\echo '=== Q2 趋势与签到率 ==='
WITH days AS (
    SELECT :'d1'::date + i AS day
    FROM generate_series(0, :'d2'::date - :'d1'::date) g(i)
), base AS (
    SELECT study_date,
           sum(reservations_count)::bigint AS reservations_count,
           sum(study_minutes)::bigint AS study_minutes,
           sum(no_show_count)::bigint AS no_show_count
    FROM v_daily_room_stats
    WHERE study_date BETWEEN :'d1'::date AND :'d2'::date
      AND (:'rid'::bigint = 0 OR room_id = :'rid'::bigint)
    GROUP BY study_date
), due AS (
    SELECT study_date,
           count(*)::bigint AS eligible,
           count(*) FILTER (WHERE attended)::bigint AS signed
    FROM v_reservation_details
    WHERE study_date BETWEEN :'d1'::date AND :'d2'::date
      AND (:'rid'::bigint = 0 OR room_id = :'rid'::bigint)
      AND status <> 'CANCELLED'
      AND deadline <= :'at'::timestamptz
    GROUP BY study_date
)
SELECT d.day,
       coalesce(b.reservations_count, 0)::bigint AS reservations_count,
       coalesce(b.study_minutes, 0)::bigint AS study_minutes,
       coalesce(b.no_show_count, 0)::bigint AS no_show_count,
       coalesce(u.signed, 0)::bigint AS signed,
       coalesce(u.eligible, 0)::bigint AS eligible,
       coalesce(u.signed, 0)::numeric / nullif(u.eligible, 0) AS attendance_rate
FROM days d
LEFT JOIN base b ON b.study_date = d.day
LEFT JOIN due u ON u.study_date = d.day
ORDER BY d.day;

\echo '=== Q3 个人日历与已完成明细 ==='
SELECT :'d1'::date + i AS day,
       coalesce(u.study_minutes, 0)::bigint AS study_minutes,
       coalesce(u.completed_count, 0)::bigint AS completed_count,
       coalesce(u.no_show_count, 0)::bigint AS no_show_count
FROM generate_series(0, :'d2'::date - :'d1'::date) g(i)
LEFT JOIN v_user_study_stats u
  ON u.user_id = :'uid'::bigint AND u.study_date = :'d1'::date + i
ORDER BY day;

SELECT d.reservation_id, d.study_date AS day, d.room_id, h.name AS room_name,
       d.seat_number, d.start_time, d.end_time, d.study_minutes
FROM v_reservation_details d
JOIN study_rooms h ON h.id = d.room_id
WHERE d.user_id = :'uid'::bigint
  AND d.study_date BETWEEN :'d1'::date AND :'d2'::date
  AND d.status = 'COMPLETED'
ORDER BY d.start_time, d.reservation_id;

\echo '=== Q4 预约时段热力图（星期 × 小时座分钟） ==='
WITH bounds AS (
    SELECT :'d1'::date AS d1, :'d2'::date AS d2
), slots AS (
    SELECT (b.d1 + i) AS day,
           extract(isodow FROM (b.d1 + i))::int AS weekday,
           h,
           (((b.d1 + i) + make_time(h, 0, 0)) AT TIME ZONE 'Asia/Shanghai') AS lo
    FROM bounds b,
         generate_series(0, b.d2 - b.d1) g(i),
         generate_series(0, 23) k(h)
), volume AS (
    SELECT s.weekday, s.h,
           sum(extract(epoch FROM (
               least(d.end_time, s.lo + interval '1 hour')
               - greatest(d.start_time, s.lo)
           )) / 60) AS minutes
    FROM slots s
    JOIN v_reservation_details d
      ON d.study_date = s.day
     AND d.status <> 'CANCELLED'
     AND (:'rid'::bigint = 0 OR d.room_id = :'rid'::bigint)
     AND d.start_time < s.lo + interval '1 hour'
     AND d.end_time > s.lo
    GROUP BY s.weekday, s.h
)
SELECT w.weekday, k.h, coalesce(v.minutes, 0)::bigint AS seat_minutes
FROM generate_series(1, 7) w(weekday)
CROSS JOIN generate_series(0, 23) k(h)
LEFT JOIN volume v ON v.weekday = w.weekday AND v.h = k.h
ORDER BY w.weekday, k.h;

\echo '=== Q5 热门座位（并列 dense_rank，前 5 行） ==='
WITH totals AS (
    SELECT d.room_id, h.name AS room_name, d.seat_id, d.seat_number,
           count(*)::bigint AS n
    FROM v_reservation_details d
    JOIN study_rooms h ON h.id = d.room_id
    WHERE d.study_date BETWEEN :'d1'::date AND :'d2'::date
      AND d.status <> 'CANCELLED'
      AND (:'rid'::bigint = 0 OR d.room_id = :'rid'::bigint)
    GROUP BY d.room_id, h.name, d.seat_id, d.seat_number
), ranked AS (
    SELECT dense_rank() OVER (ORDER BY n DESC)::bigint AS rank,
           room_id, room_name, seat_id, seat_number, n AS count
    FROM totals
)
SELECT rank, room_id, room_name, seat_id, seat_number, count
FROM ranked
ORDER BY count DESC, room_id, seat_id
LIMIT 5;

\echo '=== Q6 期间未预约座位（含停用/维修） ==='
SELECT s.room_id, h.name AS room_name, s.id AS seat_id, s.seat_number
FROM seats s
JOIN study_rooms h ON h.id = s.room_id
WHERE (:'rid'::bigint = 0 OR s.room_id = :'rid'::bigint)
  AND NOT EXISTS (
      SELECT 1 FROM reservations r
      WHERE r.seat_id = s.id
        AND r.status <> 'CANCELLED'
        AND r.start_time >= (:'d1'::date::timestamp AT TIME ZONE 'Asia/Shanghai')
        AND r.start_time < ((:'d2'::date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai')
  )
ORDER BY s.room_id, s.id;

\echo '=== Q7 全历史从未预约座位（含取消也算出现过） ==='
SELECT s.room_id, s.id AS seat_id, s.seat_number
FROM seats s
WHERE (:'rid'::bigint = 0 OR s.room_id = :'rid'::bigint)
  AND NOT EXISTS (
      SELECT 1 FROM reservations r WHERE r.seat_id = s.id
  )
ORDER BY s.room_id, s.id;

COMMIT;
