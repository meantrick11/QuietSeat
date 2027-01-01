-- M7.1 统计普通视图。依赖 01_schema、02_constraints、05_functions 已加载，不含事务控制。
-- 四个视图只读事实与稀疏聚合，不固化当前时钟、比率、历史容量或会话/敏感数据。

CREATE OR REPLACE VIEW v_reservation_details AS
SELECT
    r.id AS reservation_id,
    r.user_id,
    s.room_id,
    r.seat_id,
    s.seat_number,
    r.start_time,
    r.end_time,
    r.status,
    r.check_in_time,
    r.check_out_time,
    (r.start_time AT TIME ZONE 'Asia/Shanghai')::date AS study_date,
    r.start_time + interval '15 minutes' AS deadline,
    r.status IN ('CHECKED_IN', 'COMPLETED') AS attended,
    CASE
        WHEN r.status = 'COMPLETED' THEN
            calculate_study_minutes(r.check_in_time, r.check_out_time, r.start_time, r.end_time)
        ELSE 0
    END AS study_minutes
FROM reservations r
JOIN seats s ON s.id = r.seat_id;

-- 一空间一行，空房保留；只表达当前设备状态，不叠加周计划或闭馆。
CREATE OR REPLACE VIEW v_room_capacity AS
SELECT
    h.id AS room_id,
    h.name AS room_name,
    h.status AS room_status,
    count(s.id) AS total_seats,
    count(s.id) FILTER (WHERE s.status = 'ACTIVE') AS active_seats,
    count(s.id) FILTER (WHERE s.status = 'MAINTENANCE') AS maintenance_seats,
    count(s.id) FILTER (WHERE s.status = 'DISABLED') AS disabled_seats
FROM study_rooms h
LEFT JOIN seats s ON s.room_id = h.id
GROUP BY h.id, h.name, h.status;

-- 有预约的学生日，稀疏聚合；跨空间汇总一次，不固化当前时钟或比率。
CREATE OR REPLACE VIEW v_user_study_stats AS
SELECT
    user_id,
    study_date,
    count(*) FILTER (WHERE status <> 'CANCELLED') AS reservations_count,
    count(*) FILTER (WHERE status = 'COMPLETED') AS completed_count,
    count(*) FILTER (WHERE status = 'NO_SHOW') AS no_show_count,
    sum(study_minutes) AS study_minutes
FROM v_reservation_details
GROUP BY user_id, study_date;

-- 有预约的房间日，稀疏聚合；保留原始计数，不固化当前时钟、签到率、上座率或历史容量。
CREATE OR REPLACE VIEW v_daily_room_stats AS
SELECT
    room_id,
    study_date,
    count(*) FILTER (WHERE status <> 'CANCELLED') AS reservations_count,
    count(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_count,
    count(*) FILTER (WHERE status = 'COMPLETED') AS completed_count,
    count(*) FILTER (WHERE status = 'NO_SHOW') AS no_show_count,
    sum(study_minutes) AS study_minutes
FROM v_reservation_details
GROUP BY room_id, study_date;
