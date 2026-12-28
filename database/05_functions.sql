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
