-- M7.1 统计视图独立反例与对账。仅在授权 quietseat_test 单事务执行，结尾回滚。
-- 期望退出码 0，包含 M71 views checks passed 与残留计数 0 0 0 0。
\set ON_ERROR_STOP on

-- 写入夹具或创建任何测试对象前，强制校验真实目标；不依赖注释或最终回滚。
DO $$
BEGIN
    IF current_database() <> 'quietseat_test'
       OR host(inet_server_addr()) IS DISTINCT FROM '127.0.0.1'
       OR inet_server_port() IS DISTINCT FROM 5432 THEN
        RAISE EXCEPTION 'M71 测试仅允许 127.0.0.1:5432/quietseat_test，当前 db=%，host=%，port=%',
            current_database(),
            coalesce(host(inet_server_addr()), '<null>'),
            coalesce(inet_server_port()::text, '<null>')
            USING ERRCODE = 'M7102';
    END IF;
    RAISE NOTICE 'M71 target guard passed: db=%, host=%, port=%',
        current_database(), host(inet_server_addr()), inet_server_port();
END $$;

BEGIN;

SELECT set_config('quietseat.actor_role', 'SYSTEM', true),
       set_config('quietseat.operator_id', '', true),
       set_config('quietseat.audit_reason', 'M71视图测试夹具', true);

-- 目标守卫的正反例：仅测试允许列表逻辑，不连接其他数据库。
CREATE FUNCTION pg_temp.m71_assert_target(p_db text, p_host text, p_port integer)
RETURNS void
LANGUAGE plpgsql
AS $$
BEGIN
    IF p_db IS DISTINCT FROM 'quietseat_test'
       OR p_host IS DISTINCT FROM '127.0.0.1'
       OR p_port IS DISTINCT FROM 5432 THEN
        RAISE EXCEPTION 'M71 测试目标不符合授权' USING ERRCODE = 'M7102';
    END IF;
END;
$$;

DO $$
DECLARE
    v_case record;
    v_rejected boolean;
BEGIN
    PERFORM pg_temp.m71_assert_target(current_database(), host(inet_server_addr()), inet_server_port());
    RAISE NOTICE 'M71 target guard positive case passed';

    FOR v_case IN
        SELECT * FROM (VALUES
            ('quietseat_other', '127.0.0.1', 5432),
            ('quietseat_test', '10.0.0.5', 5432),
            ('quietseat_test', '127.0.0.1', 5433),
            ('quietseat_test', '::1', 5432),
            (NULL, '127.0.0.1', 5432),
            ('quietseat_test', NULL, 5432),
            ('quietseat_test', '127.0.0.1', NULL)
        ) AS c(p_db, p_host, p_port)
    LOOP
        v_rejected := false;
        BEGIN
            PERFORM pg_temp.m71_assert_target(v_case.p_db, v_case.p_host, v_case.p_port);
        EXCEPTION WHEN SQLSTATE 'M7102' THEN
            v_rejected := true;
        END;
        IF NOT v_rejected THEN
            RAISE EXCEPTION 'M71 非法目标未被拒绝: db=%, host=%, port=%',
                v_case.p_db, v_case.p_host, v_case.p_port;
        END IF;
    END LOOP;
    RAISE NOTICE 'M71 target guard rejected 7 controlled invalid targets';
END $$;

CREATE TEMP TABLE m71v_ids (
    name text PRIMARY KEY,
    id bigint NOT NULL
);

DO $$
DECLARE
    v_s1 bigint;
    v_s2 bigint;
    v_s3 bigint;
    v_s4 bigint;
    v_s5 bigint;
    v_s6 bigint;
    v_s7 bigint;
    v_s8 bigint;
    v_r_a16 bigint;
    v_r_empty bigint;
    v_r_cross2 bigint;
    v_r_maint bigint;
    v_r_boundary bigint;
    v_r1_a01 bigint;
    v_r1_a02 bigint;
    v_r2_b01 bigint;
    v_r3_c01 bigint;
    v_r4_d01 bigint;
    v_res bigint;
BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE username LIKE 'm71v_%')
       OR EXISTS (SELECT 1 FROM study_rooms WHERE building = 'M71V')
       OR EXISTS (SELECT 1 FROM audit_logs WHERE reason = 'M71视图测试夹具') THEN
        RAISE EXCEPTION 'M71 残留夹具标记已存在，停止执行';
    END IF;

    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s1', 'test-hash', 'M71V S1', 'STUDENT') RETURNING id INTO v_s1;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s2', 'test-hash', 'M71V S2', 'STUDENT') RETURNING id INTO v_s2;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s3', 'test-hash', 'M71V S3', 'STUDENT') RETURNING id INTO v_s3;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s4', 'test-hash', 'M71V S4', 'STUDENT') RETURNING id INTO v_s4;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s5', 'test-hash', 'M71V S5', 'STUDENT') RETURNING id INTO v_s5;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s6', 'test-hash', 'M71V S6', 'STUDENT') RETURNING id INTO v_s6;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s7', 'test-hash', 'M71V S7', 'STUDENT') RETURNING id INTO v_s7;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('m71v_s8', 'test-hash', 'M71V S8', 'STUDENT') RETURNING id INTO v_s8;

    INSERT INTO study_rooms (name, building, floor)
    VALUES ('M71V 静思', 'M71V', 1) RETURNING id INTO v_r_a16;
    INSERT INTO study_rooms (name, building, floor)
    VALUES ('M71V 空房', 'M71V', 2) RETURNING id INTO v_r_empty;
    INSERT INTO study_rooms (name, building, floor)
    VALUES ('M71V 跨房二', 'M71V', 3) RETURNING id INTO v_r_cross2;
    INSERT INTO study_rooms (name, building, floor)
    VALUES ('M71V 维修历史', 'M71V', 4) RETURNING id INTO v_r_maint;
    INSERT INTO study_rooms (name, building, floor)
    VALUES ('M71V 边界', 'M71V', 5) RETURNING id INTO v_r_boundary;

    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_r_a16, 'A01', 0, 0) RETURNING id INTO v_r1_a01;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_r_a16, 'A02', 1, 0) RETURNING id INTO v_r1_a02;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_r_cross2, 'B01', 0, 0) RETURNING id INTO v_r2_b01;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_r_maint, 'C01', 0, 0) RETURNING id INTO v_r3_c01;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_r_boundary, 'D01', 0, 0) RETURNING id INTO v_r4_d01;

    INSERT INTO m71v_ids (name, id) VALUES
        ('s1', v_s1), ('s2', v_s2), ('s3', v_s3), ('s4', v_s4),
        ('s5', v_s5), ('s6', v_s6), ('s7', v_s7), ('s8', v_s8),
        ('r_a16', v_r_a16), ('r_empty', v_r_empty), ('r_cross2', v_r_cross2),
        ('r_maint', v_r_maint), ('r_boundary', v_r_boundary),
        ('seat_a01', v_r1_a01), ('seat_a02', v_r1_a02),
        ('seat_b01', v_r2_b01), ('seat_c01', v_r3_c01), ('seat_d01', v_r4_d01);

    -- A16 四条明细：CHECKED_IN、COMPLETED、NO_SHOW、CANCELLED 各一条。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time)
    VALUES (v_s1, v_r1_a01, '2026-12-30 14:00:00+08'::timestamptz,
            '2026-12-30 16:00:00+08'::timestamptz, 'CHECKED_IN',
            '2026-12-30 13:55:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_a16_1', v_res);

    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s1, v_r1_a02, '2026-12-30 09:30:00+08'::timestamptz,
            '2026-12-30 11:00:00+08'::timestamptz, 'COMPLETED',
            '2026-12-30 09:25:00+08'::timestamptz,
            '2026-12-30 11:00:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_a16_2', v_res);

    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status)
    VALUES (v_s2, v_r1_a01, '2026-12-30 11:00:00+08'::timestamptz,
            '2026-12-30 12:00:00+08'::timestamptz, 'NO_SHOW')
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_a16_3', v_res);

    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, cancelled_at)
    VALUES (v_s2, v_r1_a02, '2026-12-30 14:00:00+08'::timestamptz,
            '2026-12-30 16:00:00+08'::timestamptz, 'CANCELLED',
            '2026-12-30 13:30:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_a16_4', v_res);

    -- 同一学生同日跨两个空间，完成分钟应合并为 150 且只有一个学生日行。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s3, v_r1_a01, '2026-12-26 09:00:00+08'::timestamptz,
            '2026-12-26 10:00:00+08'::timestamptz, 'COMPLETED',
            '2026-12-26 08:55:00+08'::timestamptz,
            '2026-12-26 10:00:00+08'::timestamptz);
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s3, v_r2_b01, '2026-12-26 10:00:00+08'::timestamptz,
            '2026-12-26 11:30:00+08'::timestamptz, 'COMPLETED',
            '2026-12-26 10:00:00+08'::timestamptz,
            '2026-12-26 11:30:00+08'::timestamptz);

    -- 仅取消日：保留稀疏行，但非取消计数和完成分钟为 0。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, cancelled_at)
    VALUES (v_s4, v_r2_b01, '2026-12-27 09:00:00+08'::timestamptz,
            '2026-12-27 10:00:00+08'::timestamptz, 'CANCELLED',
            '2026-12-27 08:30:00+08'::timestamptz);

    -- 提前签到并在 15:00 提前结束：实际完成 60 分钟。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s5, v_r2_b01, '2026-12-29 14:00:00+08'::timestamptz,
            '2026-12-29 16:00:00+08'::timestamptz, 'COMPLETED',
            '2026-12-29 13:55:00+08'::timestamptz,
            '2026-12-29 15:00:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_early', v_res);

    -- 59 秒完成向下取整为 0 分钟，但完成场次仍为 1。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s6, v_r2_b01, '2026-12-28 14:00:00+08'::timestamptz,
            '2026-12-28 15:00:00+08'::timestamptz, 'COMPLETED',
            '2026-12-28 14:02:40+08'::timestamptz,
            '2026-12-28 14:03:39+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_59s', v_res);

    -- 历史完成记录所在座位随后改为维修，历史分钟和明细必须保留。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s7, v_r3_c01, '2026-12-25 09:00:00+08'::timestamptz,
            '2026-12-25 10:30:00+08'::timestamptz, 'COMPLETED',
            '2026-12-25 08:55:00+08'::timestamptz,
            '2026-12-25 10:30:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_maint', v_res);
    UPDATE seats SET status = 'MAINTENANCE' WHERE id = v_r3_c01;

    -- UTC 前一日的时间戳在上海已经是次日，用于验证 study_date 不随会话时区变化。
    INSERT INTO reservations (user_id, seat_id, start_time, end_time, status, check_in_time, check_out_time)
    VALUES (v_s8, v_r4_d01, '2031-03-01 00:30:00+08'::timestamptz,
            '2031-03-01 01:00:00+08'::timestamptz, 'COMPLETED',
            '2031-03-01 00:25:00+08'::timestamptz,
            '2031-03-01 01:00:00+08'::timestamptz)
    RETURNING id INTO v_res;
    INSERT INTO m71v_ids (name, id) VALUES ('res_boundary', v_res);
END $$;

DO $$
DECLARE
    v_bad integer;
BEGIN
    IF (SELECT count(*) FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema() AND c.relkind = 'v'
          AND c.relname IN ('v_reservation_details', 'v_room_capacity',
                            'v_user_study_stats', 'v_daily_room_stats')) <> 4 THEN
        RAISE EXCEPTION 'M71 四视图缺失或不是普通视图';
    END IF;

    IF (SELECT count(*) FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'v_reservation_details') <> 14
       OR (SELECT count(*) FROM information_schema.columns
           WHERE table_schema = current_schema() AND table_name = 'v_room_capacity') <> 7
       OR (SELECT count(*) FROM information_schema.columns
           WHERE table_schema = current_schema() AND table_name = 'v_user_study_stats') <> 6
       OR (SELECT count(*) FROM information_schema.columns
           WHERE table_schema = current_schema() AND table_name = 'v_daily_room_stats') <> 7 THEN
        RAISE EXCEPTION 'M71 四视图列数量不符';
    END IF;

    WITH expected(view_name, ordinal, column_name, data_type, max_len) AS (
        VALUES
            ('v_reservation_details', 1, 'reservation_id', 'bigint', NULL::integer),
            ('v_reservation_details', 2, 'user_id', 'bigint', NULL),
            ('v_reservation_details', 3, 'room_id', 'bigint', NULL),
            ('v_reservation_details', 4, 'seat_id', 'bigint', NULL),
            ('v_reservation_details', 5, 'seat_number', 'character varying', 16),
            ('v_reservation_details', 6, 'start_time', 'timestamp with time zone', NULL),
            ('v_reservation_details', 7, 'end_time', 'timestamp with time zone', NULL),
            ('v_reservation_details', 8, 'status', 'text', NULL),
            ('v_reservation_details', 9, 'check_in_time', 'timestamp with time zone', NULL),
            ('v_reservation_details', 10, 'check_out_time', 'timestamp with time zone', NULL),
            ('v_reservation_details', 11, 'study_date', 'date', NULL),
            ('v_reservation_details', 12, 'deadline', 'timestamp with time zone', NULL),
            ('v_reservation_details', 13, 'attended', 'boolean', NULL),
            ('v_reservation_details', 14, 'study_minutes', 'integer', NULL),
            ('v_room_capacity', 1, 'room_id', 'bigint', NULL),
            ('v_room_capacity', 2, 'room_name', 'character varying', 100),
            ('v_room_capacity', 3, 'room_status', 'text', NULL),
            ('v_room_capacity', 4, 'total_seats', 'bigint', NULL),
            ('v_room_capacity', 5, 'active_seats', 'bigint', NULL),
            ('v_room_capacity', 6, 'maintenance_seats', 'bigint', NULL),
            ('v_room_capacity', 7, 'disabled_seats', 'bigint', NULL),
            ('v_user_study_stats', 1, 'user_id', 'bigint', NULL),
            ('v_user_study_stats', 2, 'study_date', 'date', NULL),
            ('v_user_study_stats', 3, 'reservations_count', 'bigint', NULL),
            ('v_user_study_stats', 4, 'completed_count', 'bigint', NULL),
            ('v_user_study_stats', 5, 'no_show_count', 'bigint', NULL),
            ('v_user_study_stats', 6, 'study_minutes', 'bigint', NULL),
            ('v_daily_room_stats', 1, 'room_id', 'bigint', NULL),
            ('v_daily_room_stats', 2, 'study_date', 'date', NULL),
            ('v_daily_room_stats', 3, 'reservations_count', 'bigint', NULL),
            ('v_daily_room_stats', 4, 'cancelled_count', 'bigint', NULL),
            ('v_daily_room_stats', 5, 'completed_count', 'bigint', NULL),
            ('v_daily_room_stats', 6, 'no_show_count', 'bigint', NULL),
            ('v_daily_room_stats', 7, 'study_minutes', 'bigint', NULL)
    )
    SELECT count(*) INTO v_bad
    FROM expected e
    LEFT JOIN information_schema.columns c
      ON c.table_schema = current_schema()
     AND c.table_name = e.view_name
     AND c.ordinal_position = e.ordinal
    WHERE c.table_name IS NULL
       OR c.column_name <> e.column_name
       OR c.data_type <> e.data_type
       OR (e.max_len IS NOT NULL
           AND c.character_maximum_length IS DISTINCT FROM e.max_len);
    IF v_bad <> 0 THEN
        RAISE EXCEPTION 'M71 视图列签名不符：%', v_bad;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_depend dep
        JOIN pg_rewrite rw ON rw.oid = dep.objid
        JOIN pg_class v ON v.oid = rw.ev_class
        JOIN pg_proc p ON p.oid = dep.refobjid
        JOIN pg_namespace n ON n.oid = v.relnamespace
        WHERE n.nspname = current_schema()
          AND v.relname = 'v_reservation_details'
          AND p.proname = 'calculate_study_minutes'
    ) THEN
        RAISE EXCEPTION 'M71 v_reservation_details 未依赖 calculate_study_minutes';
    END IF;
END $$;

DO $$
DECLARE
    v_s1 bigint;
    v_s2 bigint;
    v_r_a16 bigint;
    v_r_empty bigint;
    v_res1 bigint;
    v_res2 bigint;
    v_res3 bigint;
    v_res4 bigint;
    v_n bigint;
    v_occupied bigint;
    v_capacity bigint;
    v_eligible bigint;
    v_signed bigint;
    v_seat_minutes numeric;
BEGIN
    SELECT id INTO v_s1 FROM m71v_ids WHERE name = 's1';
    SELECT id INTO v_s2 FROM m71v_ids WHERE name = 's2';
    SELECT id INTO v_r_a16 FROM m71v_ids WHERE name = 'r_a16';
    SELECT id INTO v_r_empty FROM m71v_ids WHERE name = 'r_empty';
    SELECT id INTO v_res1 FROM m71v_ids WHERE name = 'res_a16_1';
    SELECT id INTO v_res2 FROM m71v_ids WHERE name = 'res_a16_2';
    SELECT id INTO v_res3 FROM m71v_ids WHERE name = 'res_a16_3';
    SELECT id INTO v_res4 FROM m71v_ids WHERE name = 'res_a16_4';

    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE room_id = v_r_a16 AND study_date = '2026-12-30'::date;
    IF v_n <> 4 THEN
        RAISE EXCEPTION 'M71 A16 明细行数应为 4，实际 %', v_n;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_reservation_details
        WHERE reservation_id = v_res1 AND user_id = v_s1 AND room_id = v_r_a16
          AND seat_number = 'A01' AND status = 'CHECKED_IN'
          AND attended IS TRUE AND study_minutes = 0
          AND study_date = '2026-12-30'::date
          AND check_in_time = '2026-12-30 13:55:00+08'::timestamptz
          AND check_out_time IS NULL
          AND deadline = '2026-12-30 14:15:00+08'::timestamptz
    ) THEN
        RAISE EXCEPTION 'M71 A16 提前签到明细不符';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_reservation_details
        WHERE reservation_id = v_res2 AND user_id = v_s1 AND room_id = v_r_a16
          AND seat_number = 'A02' AND status = 'COMPLETED'
          AND attended IS TRUE AND study_minutes = 90
          AND study_date = '2026-12-30'::date
          AND deadline = '2026-12-30 09:45:00+08'::timestamptz
    ) THEN
        RAISE EXCEPTION 'M71 A16 完成明细不符';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_reservation_details
        WHERE reservation_id = v_res3 AND user_id = v_s2 AND room_id = v_r_a16
          AND status = 'NO_SHOW' AND attended IS FALSE AND study_minutes = 0
          AND deadline = '2026-12-30 11:15:00+08'::timestamptz
    ) THEN
        RAISE EXCEPTION 'M71 A16 违约明细不符';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_reservation_details
        WHERE reservation_id = v_res4 AND user_id = v_s2 AND room_id = v_r_a16
          AND status = 'CANCELLED' AND attended IS FALSE AND study_minutes = 0
          AND deadline = '2026-12-30 14:15:00+08'::timestamptz
    ) THEN
        RAISE EXCEPTION 'M71 A16 取消明细不符';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_room_capacity
    WHERE room_id = v_r_a16 AND total_seats = 2 AND active_seats = 2
      AND maintenance_seats = 0 AND disabled_seats = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 A16 空间容量行不符';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_room_capacity
    WHERE room_id = v_r_empty AND total_seats = 0 AND active_seats = 0
      AND maintenance_seats = 0 AND disabled_seats = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 空房应保留一行且所有座位计数为 0';
    END IF;

    IF EXISTS (SELECT 1 FROM v_daily_room_stats WHERE room_id = v_r_empty) THEN
        RAISE EXCEPTION 'M71 无预约空房不应生成日聚合行';
    END IF;
    IF EXISTS (SELECT 1 FROM v_daily_room_stats
               WHERE room_id = v_r_a16 AND study_date = '2026-12-31'::date) THEN
        RAISE EXCEPTION 'M71 无预约日期不应生成日聚合行';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_user_study_stats
    WHERE user_id IN (v_s1, v_s2) AND study_date = '2026-12-30'::date;
    IF v_n <> 2 THEN
        RAISE EXCEPTION 'M71 A16 学生日行数应为 2，实际 %', v_n;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_user_study_stats
        WHERE user_id = v_s1 AND study_date = '2026-12-30'::date
          AND reservations_count = 2 AND completed_count = 1
          AND no_show_count = 0 AND study_minutes = 90
    ) THEN
        RAISE EXCEPTION 'M71 S1 学生日聚合不符';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_user_study_stats
        WHERE user_id = v_s2 AND study_date = '2026-12-30'::date
          AND reservations_count = 1 AND completed_count = 0
          AND no_show_count = 1 AND study_minutes = 0
    ) THEN
        RAISE EXCEPTION 'M71 S2 学生日聚合不符';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_daily_room_stats
    WHERE room_id = v_r_a16 AND study_date = '2026-12-30'::date;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 A16 房间日行数应为 1，实际 %', v_n;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_daily_room_stats
        WHERE room_id = v_r_a16 AND study_date = '2026-12-30'::date
          AND reservations_count = 3 AND cancelled_count = 1
          AND completed_count = 1 AND no_show_count = 1
          AND study_minutes = 90
    ) THEN
        RAISE EXCEPTION 'M71 A16 房间日聚合不符';
    END IF;

    -- 以下为下游可推导性，不是 M7.2/M7.3 完整 A16 验收。
    SELECT active_seats INTO v_capacity FROM v_room_capacity WHERE room_id = v_r_a16;
    SELECT count(*) INTO v_occupied
    FROM v_reservation_details d
    JOIN seats s ON s.id = d.seat_id
    WHERE d.room_id = v_r_a16 AND s.status = 'ACTIVE' AND d.status = 'CHECKED_IN'
      AND greatest(d.start_time, d.check_in_time) <= '2026-12-30 15:30:00+08'::timestamptz
      AND '2026-12-30 15:30:00+08'::timestamptz < d.end_time;
    IF v_occupied <> 1 OR v_capacity <> 2 THEN
        RAISE EXCEPTION 'M71 A16 当前上座推导应为 1/2，实际 %/%', v_occupied, v_capacity;
    END IF;

    SELECT count(*) FILTER (WHERE status <> 'CANCELLED'
                              AND deadline <= '2026-12-30 15:30:00+08'::timestamptz),
           count(*) FILTER (WHERE status <> 'CANCELLED'
                              AND deadline <= '2026-12-30 15:30:00+08'::timestamptz
                              AND attended)
    INTO v_eligible, v_signed
    FROM v_reservation_details
    WHERE room_id = v_r_a16 AND study_date = '2026-12-30'::date;
    IF v_eligible <> 3 OR v_signed <> 2 THEN
        RAISE EXCEPTION 'M71 A16 签到率推导应为 2/3，实际 %/%', v_signed, v_eligible;
    END IF;

    SELECT coalesce(sum(extract(epoch FROM (end_time - start_time)) / 60), 0)
    INTO v_seat_minutes
    FROM v_reservation_details
    WHERE room_id = v_r_a16 AND study_date = '2026-12-30'::date
      AND status <> 'CANCELLED';
    IF v_seat_minutes <> 270 THEN
        RAISE EXCEPTION 'M71 A16 预约覆盖座分钟应为 270，实际 %', v_seat_minutes;
    END IF;

    RAISE NOTICE 'M71 A16 下游可推导性（非完整 A16）：上座 1/2，签到 2/3，完成 90 分钟，覆盖 270 座分钟';
END $$;

DO $$
DECLARE
    v_s3 bigint;
    v_s4 bigint;
    v_r_a16 bigint;
    v_r_cross2 bigint;
    v_n bigint;
BEGIN
    SELECT id INTO v_s3 FROM m71v_ids WHERE name = 's3';
    SELECT id INTO v_s4 FROM m71v_ids WHERE name = 's4';
    SELECT id INTO v_r_a16 FROM m71v_ids WHERE name = 'r_a16';
    SELECT id INTO v_r_cross2 FROM m71v_ids WHERE name = 'r_cross2';

    SELECT count(*) INTO v_n
    FROM v_user_study_stats
    WHERE user_id = v_s3 AND study_date = '2026-12-26'::date
      AND reservations_count = 2 AND completed_count = 2
      AND no_show_count = 0 AND study_minutes = 150;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 同日跨房学生日应合并为一条 150 分钟记录';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM v_daily_room_stats
        WHERE room_id = v_r_a16 AND study_date = '2026-12-26'::date
          AND reservations_count = 1 AND cancelled_count = 0
          AND completed_count = 1 AND no_show_count = 0
          AND study_minutes = 60
    ) OR NOT EXISTS (
        SELECT 1 FROM v_daily_room_stats
        WHERE room_id = v_r_cross2 AND study_date = '2026-12-26'::date
          AND reservations_count = 1 AND cancelled_count = 0
          AND completed_count = 1 AND no_show_count = 0
          AND study_minutes = 90
    ) THEN
        RAISE EXCEPTION 'M71 同日跨房房间日应分别为 60/90 分钟且不放大';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_user_study_stats
    WHERE user_id = v_s4 AND study_date = '2026-12-27'::date
      AND reservations_count = 0 AND completed_count = 0
      AND no_show_count = 0 AND study_minutes = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 仅取消学生日应保留一行且计数分钟为 0';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_daily_room_stats
    WHERE room_id = v_r_cross2 AND study_date = '2026-12-27'::date
      AND reservations_count = 0 AND cancelled_count = 1
      AND completed_count = 0 AND no_show_count = 0
      AND study_minutes = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 仅取消房间日应保留一行且非取消计数完成分钟为 0';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_user_study_stats
    WHERE user_id = v_s4 AND study_date = '2026-12-28'::date;
    IF v_n <> 0 THEN
        RAISE EXCEPTION 'M71 无预约学生日不应生成稀疏行';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_daily_room_stats
    WHERE room_id = v_r_cross2 AND study_date = '2026-12-30'::date;
    IF v_n <> 0 THEN
        RAISE EXCEPTION 'M71 无预约房间日不应生成稀疏行';
    END IF;
END $$;

DO $$
DECLARE
    v_s6 bigint;
    v_s8 bigint;
    v_r_cross2 bigint;
    v_r_maint bigint;
    v_r_boundary bigint;
    v_res_early bigint;
    v_res_59s bigint;
    v_res_maint bigint;
    v_res_boundary bigint;
    v_n bigint;
    v_epoch numeric;
    v_expected_epoch numeric;
BEGIN
    SELECT id INTO v_s6 FROM m71v_ids WHERE name = 's6';
    SELECT id INTO v_s8 FROM m71v_ids WHERE name = 's8';
    SELECT id INTO v_r_cross2 FROM m71v_ids WHERE name = 'r_cross2';
    SELECT id INTO v_r_maint FROM m71v_ids WHERE name = 'r_maint';
    SELECT id INTO v_r_boundary FROM m71v_ids WHERE name = 'r_boundary';
    SELECT id INTO v_res_early FROM m71v_ids WHERE name = 'res_early';
    SELECT id INTO v_res_59s FROM m71v_ids WHERE name = 'res_59s';
    SELECT id INTO v_res_maint FROM m71v_ids WHERE name = 'res_maint';
    SELECT id INTO v_res_boundary FROM m71v_ids WHERE name = 'res_boundary';

    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_early AND status = 'COMPLETED'
      AND attended IS TRUE AND study_minutes = 60;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 提前签到并提前结束应计 60 分钟';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_59s AND status = 'COMPLETED'
      AND attended IS TRUE AND study_minutes = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 59 秒完成应向下取整为 0 分钟';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM v_user_study_stats
        WHERE user_id = v_s6 AND study_date = '2026-12-28'::date
          AND completed_count = 1 AND study_minutes = 0
    ) THEN
        RAISE EXCEPTION 'M71 0 分钟完成仍应计入完成场次且不增加学习分钟';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM v_daily_room_stats
        WHERE room_id = v_r_cross2 AND study_date = '2026-12-28'::date
          AND completed_count = 1 AND study_minutes = 0
    ) THEN
        RAISE EXCEPTION 'M71 房间日 0 分钟完成应保留完成场次';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_room_capacity
    WHERE room_id = v_r_maint AND total_seats = 1 AND active_seats = 0
      AND maintenance_seats = 1 AND disabled_seats = 0;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 当前维修应反映在容量视图';
    END IF;
    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_maint AND status = 'COMPLETED'
      AND study_minutes = 90;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 当前维修不应抹去历史完成记录';
    END IF;

    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_boundary AND study_date = '2031-03-01'::date
      AND study_minutes = 30;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 上海自然日边界应归入 2031-03-01';
    END IF;

    v_expected_epoch := extract(epoch FROM '2031-03-01 00:45:00+08'::timestamptz);
    SELECT extract(epoch FROM deadline) INTO v_epoch
    FROM v_reservation_details WHERE reservation_id = v_res_boundary;
    IF v_epoch IS DISTINCT FROM v_expected_epoch THEN
        RAISE EXCEPTION 'M71 deadline 绝对时间不符：% != %', v_epoch, v_expected_epoch;
    END IF;

    PERFORM set_config('TimeZone', 'UTC', true);
    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_boundary AND study_date = '2031-03-01'::date;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 UTC 会话时区改变了 study_date';
    END IF;
    SELECT extract(epoch FROM deadline) INTO v_epoch
    FROM v_reservation_details WHERE reservation_id = v_res_boundary;
    IF v_epoch IS DISTINCT FROM v_expected_epoch THEN
        RAISE EXCEPTION 'M71 UTC 会话时区改变了 deadline 绝对时间';
    END IF;

    PERFORM set_config('TimeZone', 'America/New_York', true);
    SELECT count(*) INTO v_n
    FROM v_reservation_details
    WHERE reservation_id = v_res_boundary AND study_date = '2031-03-01'::date;
    IF v_n <> 1 THEN
        RAISE EXCEPTION 'M71 美东会话时区改变了 study_date';
    END IF;
    SELECT extract(epoch FROM deadline) INTO v_epoch
    FROM v_reservation_details WHERE reservation_id = v_res_boundary;
    IF v_epoch IS DISTINCT FROM v_expected_epoch THEN
        RAISE EXCEPTION 'M71 美东会话时区改变了 deadline 绝对时间';
    END IF;
    PERFORM set_config('TimeZone', 'Asia/Shanghai', true);
END $$;

-- 事务内可回滚的错误候选定义，仅用于证明关键断言能捕获语义错误。
CREATE SCHEMA m71v_probe;

CREATE VIEW m71v_probe.bad_user_study_stats AS
SELECT d.user_id,
       d.study_date,
       count(*) FILTER (WHERE d.status <> 'CANCELLED') AS reservations_count,
       count(*) FILTER (WHERE d.status = 'COMPLETED') AS completed_count,
       count(*) FILTER (WHERE d.status = 'NO_SHOW') AS no_show_count,
       sum(d.study_minutes) AS study_minutes
FROM v_reservation_details d
JOIN seats s ON s.room_id = d.room_id
GROUP BY d.user_id, d.study_date;

CREATE VIEW m71v_probe.bad_room_capacity AS
SELECT h.id AS room_id,
       h.name AS room_name,
       h.status AS room_status,
       count(s.id) AS total_seats,
       count(s.id) FILTER (WHERE s.status = 'ACTIVE') AS active_seats,
       count(s.id) FILTER (WHERE s.status = 'MAINTENANCE') AS maintenance_seats,
       count(s.id) FILTER (WHERE s.status = 'DISABLED') AS disabled_seats
FROM study_rooms h
JOIN seats s ON s.room_id = h.id
GROUP BY h.id, h.name, h.status;

CREATE VIEW m71v_probe.bad_reservation_details AS
SELECT d.reservation_id,
       d.user_id,
       d.room_id,
       d.seat_id,
       d.seat_number,
       d.start_time,
       d.end_time,
       d.status,
       d.check_in_time,
       d.check_out_time,
       d.study_date,
       d.deadline,
       d.attended,
       CASE WHEN d.status = 'COMPLETED' THEN
           floor(extract(epoch FROM (d.end_time - d.start_time)) / 60)::integer
       ELSE 0 END AS study_minutes
FROM v_reservation_details d;

DO $$
DECLARE
    v_s1 bigint;
    v_r_empty bigint;
    v_res_early bigint;
    v_count bigint;
BEGIN
    SELECT id INTO v_s1 FROM m71v_ids WHERE name = 's1';
    SELECT id INTO v_r_empty FROM m71v_ids WHERE name = 'r_empty';
    SELECT id INTO v_res_early FROM m71v_ids WHERE name = 'res_early';

    BEGIN
        SELECT reservations_count INTO v_count
        FROM m71v_probe.bad_user_study_stats
        WHERE user_id = v_s1 AND study_date = '2026-12-30'::date;
        IF v_count IS DISTINCT FROM 2 THEN
            RAISE EXCEPTION 'M71 断言捕获关联放大：实际 %，期望 2', v_count USING ERRCODE = 'P0001';
        END IF;
        RAISE EXCEPTION 'M71 关联放大错误候选未被断言捕获' USING ERRCODE = 'M7101';
    EXCEPTION WHEN SQLSTATE 'P0001' THEN
        IF SQLERRM NOT LIKE 'M71 断言捕获关联放大%' THEN
            RAISE;
        END IF;
        RAISE NOTICE 'M71 错误候选验证：%', SQLERRM;
    END;

    BEGIN
        SELECT count(*) INTO v_count
        FROM m71v_probe.bad_room_capacity WHERE room_id = v_r_empty;
        IF v_count IS DISTINCT FROM 1 THEN
            RAISE EXCEPTION 'M71 断言捕获空房漏计：实际 %，期望 1', v_count USING ERRCODE = 'P0001';
        END IF;
        RAISE EXCEPTION 'M71 空房漏计错误候选未被断言捕获' USING ERRCODE = 'M7101';
    EXCEPTION WHEN SQLSTATE 'P0001' THEN
        IF SQLERRM NOT LIKE 'M71 断言捕获空房漏计%' THEN
            RAISE;
        END IF;
        RAISE NOTICE 'M71 错误候选验证：%', SQLERRM;
    END;

    BEGIN
        SELECT study_minutes INTO v_count
        FROM m71v_probe.bad_reservation_details
        WHERE reservation_id = v_res_early;
        IF v_count IS DISTINCT FROM 60 THEN
            RAISE EXCEPTION 'M71 断言捕获完成分钟误算：实际 %，期望 60', v_count USING ERRCODE = 'P0001';
        END IF;
        RAISE EXCEPTION 'M71 完成分钟误算错误候选未被断言捕获' USING ERRCODE = 'M7101';
    EXCEPTION WHEN SQLSTATE 'P0001' THEN
        IF SQLERRM NOT LIKE 'M71 断言捕获完成分钟误算%' THEN
            RAISE;
        END IF;
        RAISE NOTICE 'M71 错误候选验证：%', SQLERRM;
    END;
END $$;

ROLLBACK;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE username LIKE 'm71v_%')
       OR EXISTS (SELECT 1 FROM study_rooms WHERE building = 'M71V')
       OR EXISTS (SELECT 1 FROM audit_logs WHERE reason = 'M71视图测试夹具')
       OR EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'm71v_probe')
       OR to_regclass('pg_temp.m71v_ids') IS NOT NULL
       OR to_regprocedure('pg_temp.m71_assert_target(text,text,integer)') IS NOT NULL THEN
        RAISE EXCEPTION 'M71 测试夹具、守卫函数、探针对象或审计未随事务回滚';
    END IF;

    IF (SELECT count(*) FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema() AND c.relkind = 'v'
          AND c.relname IN ('v_reservation_details', 'v_room_capacity',
                            'v_user_study_stats', 'v_daily_room_stats')) <> 4 THEN
        RAISE EXCEPTION 'M71 回滚后正式视图未完整保留';
    END IF;
END $$;

SELECT
    (SELECT count(*) FROM users WHERE username LIKE 'm71v_%') AS residual_users,
    (SELECT count(*) FROM study_rooms WHERE building = 'M71V') AS residual_rooms,
    (SELECT count(*) FROM audit_logs WHERE reason = 'M71视图测试夹具') AS residual_audit,
    (SELECT count(*) FROM pg_namespace WHERE nspname = 'm71v_probe') AS residual_schema;

SELECT 'M71 views checks passed' AS result;
