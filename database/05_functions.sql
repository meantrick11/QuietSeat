-- 可用座位查询。仅在起止有效、同一上海本地日期且完整落在周开放区间内时返回可选座位。
CREATE OR REPLACE FUNCTION get_available_seats(
    p_room_id bigint,
    p_start_time timestamptz,
    p_end_time timestamptz
)
RETURNS TABLE (
    seat_id bigint,
    seat_number varchar(16),
    position_x integer,
    position_y integer,
    rotation smallint,
    has_power boolean,
    is_window boolean,
    is_quiet boolean
)
LANGUAGE sql
STABLE
AS $$
    SELECT s.id, s.seat_number, s.position_x, s.position_y, s.rotation,
           s.has_power, s.is_window, s.is_quiet
    FROM seats s
    JOIN study_rooms r ON r.id = s.room_id
    JOIN room_schedules rs
      ON rs.room_id = r.id
     AND rs.weekday = extract(isodow FROM (p_start_time AT TIME ZONE 'Asia/Shanghai'))
    WHERE s.room_id = p_room_id
      AND r.status = 'ACTIVE'
      AND s.status = 'ACTIVE'
      AND p_start_time IS NOT NULL
      AND p_end_time IS NOT NULL
      AND p_start_time < p_end_time
      AND (p_start_time AT TIME ZONE 'Asia/Shanghai')::date =
          (p_end_time AT TIME ZONE 'Asia/Shanghai')::date
      AND (p_start_time AT TIME ZONE 'Asia/Shanghai')::time >= rs.open_time
      AND (p_end_time AT TIME ZONE 'Asia/Shanghai')::time <= rs.close_time
      AND NOT EXISTS (
          SELECT 1
          FROM room_closures c
          WHERE c.room_id = r.id
            AND tstzrange(c.start_time, c.end_time, '[)')
                && tstzrange(p_start_time, p_end_time, '[)')
      )
      AND NOT EXISTS (
          SELECT 1
          FROM reservations res
          WHERE res.seat_id = s.id
            AND res.status IN ('BOOKED', 'CHECKED_IN')
            AND tstzrange(res.start_time, res.end_time, '[)')
                && tstzrange(p_start_time, p_end_time, '[)')
      )
    ORDER BY s.seat_number, s.id;
$$;

-- 实际学习分钟：签到与计划开始较晚者，到签退与计划结束较早者，向下取整且最小为 0。
CREATE OR REPLACE FUNCTION calculate_study_minutes(
    p_check_in_time timestamptz,
    p_check_out_time timestamptz,
    p_start_time timestamptz,
    p_end_time timestamptz
)
RETURNS integer
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT CASE
        WHEN p_check_in_time IS NULL OR p_check_out_time IS NULL
          OR p_start_time IS NULL OR p_end_time IS NULL THEN 0
        ELSE GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (
            LEAST(p_check_out_time, p_end_time) - GREATEST(p_check_in_time, p_start_time)
        )) / 60))::integer
    END;
$$;

-- 过期处理：未签到记违约并按滚动 30 天第 3 次设置 7 天限制；已签到到期按计划结束时间结算。
-- p_user_id 为空时处理全部用户（周期任务），提供时仅处理该用户（创建前按需处理）。
DROP FUNCTION IF EXISTS process_expired_reservations(timestamptz);
CREATE OR REPLACE FUNCTION process_expired_reservations(
    p_now timestamptz,
    p_user_id bigint DEFAULT NULL
)
RETURNS TABLE (
    no_show_count integer,
    completed_count integer,
    restricted_count integer
)
LANGUAGE plpgsql
AS $$
DECLARE
    rec RECORD;
    v_inserted_id bigint;
    v_window_count integer;
    v_restricted_until timestamptz;
    v_no_show_count integer := 0;
    v_completed_count integer := 0;
    v_restricted_count integer := 0;
BEGIN
    FOR rec IN
        SELECT r.id, r.user_id, r.start_time + interval '15 minutes' AS deadline
        FROM reservations r
        WHERE r.status = 'BOOKED'
          AND p_now IS NOT NULL
          AND r.start_time + interval '15 minutes' <= p_now
          AND (p_user_id IS NULL OR r.user_id = p_user_id)
        ORDER BY r.start_time, r.id
        FOR UPDATE
    LOOP
        UPDATE reservations
        SET status = 'NO_SHOW', updated_at = p_now
        WHERE id = rec.id;

        v_inserted_id := NULL;
        INSERT INTO violations (reservation_id, type, created_at)
        VALUES (rec.id, 'NO_SHOW', rec.deadline)
        ON CONFLICT (reservation_id) DO NOTHING
        RETURNING id INTO v_inserted_id;

        IF v_inserted_id IS NULL THEN
            CONTINUE;
        END IF;
        v_no_show_count := v_no_show_count + 1;

        SELECT count(*) INTO v_window_count
        FROM violations v
        JOIN reservations r2 ON r2.id = v.reservation_id
        WHERE r2.user_id = rec.user_id
          AND v.created_at > rec.deadline - interval '30 days'
          AND v.created_at <= rec.deadline;

        IF v_window_count >= 3 THEN
            SELECT u.restricted_until INTO v_restricted_until
            FROM users u
            WHERE u.id = rec.user_id
            FOR UPDATE;

            IF v_restricted_until IS NULL OR v_restricted_until <= rec.deadline THEN
                UPDATE users
                SET restricted_until = rec.deadline + interval '7 days',
                    updated_at = p_now
                WHERE id = rec.user_id;
                v_restricted_count := v_restricted_count + 1;
            END IF;
        END IF;
    END LOOP;

    UPDATE reservations
    SET status = 'COMPLETED',
        check_out_time = end_time,
        updated_at = p_now
    WHERE status = 'CHECKED_IN'
      AND p_now IS NOT NULL
      AND end_time <= p_now
      AND (p_user_id IS NULL OR user_id = p_user_id);
    GET DIAGNOSTICS v_completed_count = ROW_COUNT;

    RETURN QUERY SELECT v_no_show_count, v_completed_count, v_restricted_count;
END;
$$;
