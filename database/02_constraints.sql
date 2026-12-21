-- 同一座位和同一用户各自独立互斥。相邻区间不重叠。
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE reservations ADD CONSTRAINT exclude_seat_time_overlap
    EXCLUDE USING gist (
        seat_id WITH =,
        tstzrange(start_time, end_time, '[)') WITH &&
    ) WHERE (status IN ('BOOKED', 'CHECKED_IN'));

ALTER TABLE reservations ADD CONSTRAINT exclude_user_time_overlap
    EXCLUDE USING gist (
        user_id WITH =,
        tstzrange(start_time, end_time, '[)') WITH &&
    ) WHERE (status IN ('BOOKED', 'CHECKED_IN'));
