-- 在已初始化的专用库 quietseat_test 中执行。全部用例位于单个事务内，结尾回滚。
-- 期望退出码 0，输出包含 A03/A04 通过提示与残留计数 0 0 0。
\set ON_ERROR_STOP on

BEGIN;

DO $$
DECLARE
    v_alice bigint;
    v_bob bigint;
    v_room bigint;
    v_seat_a1 bigint;
    v_seat_a2 bigint;
    v_res_a1 bigint;
    v_res_rebook bigint;
    v_state text;
    v_constraint text;
BEGIN
    PERFORM set_config('quietseat.actor_role', 'SYSTEM', true);
    PERFORM set_config('quietseat.operator_id', '', true);
    PERFORM set_config('quietseat.audit_reason', '完整性测试夹具', true);
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('it_user_a', 'test-hash', 'Alice', 'STUDENT') RETURNING id INTO v_alice;
    INSERT INTO users (username, password_hash, real_name, role)
    VALUES ('it_user_b', 'test-hash', 'Bob', 'STUDENT') RETURNING id INTO v_bob;
    INSERT INTO study_rooms (name, building, floor)
    VALUES ('integrity-room', 'integrity-building', 1) RETURNING id INTO v_room;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_room, 'A01', 0, 0) RETURNING id INTO v_seat_a1;
    INSERT INTO seats (room_id, seat_number, position_x, position_y)
    VALUES (v_room, 'A02', 1, 0) RETURNING id INTO v_seat_a2;

    -- A03 重复学号
    BEGIN
        INSERT INTO users (username, password_hash, real_name, role)
        VALUES ('it_user_a', 'test-hash', 'Duplicate', 'STUDENT');
        RAISE EXCEPTION 'A03 duplicate username unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23505' THEN
            RAISE EXCEPTION 'A03 duplicate username: expected 23505, got % (%)', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A03 duplicate username rejected: %', v_state;
    END;

    -- A03 同房重复座号
    BEGIN
        INSERT INTO seats (room_id, seat_number, position_x, position_y)
        VALUES (v_room, 'A01', 2, 0);
        RAISE EXCEPTION 'A03 duplicate seat number unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23505' THEN
            RAISE EXCEPTION 'A03 duplicate seat number: expected 23505, got % (%)', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A03 duplicate seat number rejected: %', v_state;
    END;

    -- A03 无效外键
    BEGIN
        INSERT INTO seats (room_id, seat_number, position_x, position_y)
        VALUES (999999999, 'Z99', 9, 9);
        RAISE EXCEPTION 'A03 invalid foreign key unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23503' THEN
            RAISE EXCEPTION 'A03 invalid foreign key: expected 23503, got % (%)', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A03 invalid foreign key rejected: %', v_state;
    END;

    -- A03 结束早于开始
    BEGIN
        INSERT INTO reservations (user_id, seat_id, start_time, end_time)
        VALUES (v_alice, v_seat_a1, '2030-01-01 08:00:00+08', '2030-01-01 07:30:00+08');
        RAISE EXCEPTION 'A03 end before start unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23514' THEN
            RAISE EXCEPTION 'A03 end before start: expected 23514, got % (%)', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A03 end before start rejected: %', v_state;
    END;

    -- A03 非整点或半点起始
    BEGIN
        INSERT INTO reservations (user_id, seat_id, start_time, end_time)
        VALUES (v_alice, v_seat_a1, '2030-01-01 08:15:00+08', '2030-01-01 09:00:00+08');
        RAISE EXCEPTION 'A03 misaligned start unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23514' THEN
            RAISE EXCEPTION 'A03 misaligned start: expected 23514, got % (%)', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A03 misaligned start rejected: %', v_state;
    END;

    -- A03 合法对照，同时作为 A04 第 1 步：甲 A01 08-10
    INSERT INTO reservations (user_id, seat_id, start_time, end_time)
    VALUES (v_alice, v_seat_a1, '2030-01-01 08:00:00+08', '2030-01-01 10:00:00+08')
    RETURNING id INTO v_res_a1;
    RAISE NOTICE 'A03 legal control inserted: %', v_res_a1;

    -- A04 第 2 步：乙 A01 09-11 与甲座位冲突
    BEGIN
        INSERT INTO reservations (user_id, seat_id, start_time, end_time)
        VALUES (v_bob, v_seat_a1, '2030-01-01 09:00:00+08', '2030-01-01 11:00:00+08');
        RAISE EXCEPTION 'A04 seat conflict unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23P01' OR v_constraint <> 'exclude_seat_time_overlap' THEN
            RAISE EXCEPTION 'A04 seat conflict: expected 23P01 exclude_seat_time_overlap, got % %', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A04 seat conflict rejected: % %', v_state, v_constraint;
    END;

    -- A04 第 3 步：甲 A02 09-11 与自身 08-10 用户冲突
    BEGIN
        INSERT INTO reservations (user_id, seat_id, start_time, end_time)
        VALUES (v_alice, v_seat_a2, '2030-01-01 09:00:00+08', '2030-01-01 11:00:00+08');
        RAISE EXCEPTION 'A04 user conflict unexpectedly succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_constraint = CONSTRAINT_NAME;
        IF v_state <> '23P01' OR v_constraint <> 'exclude_user_time_overlap' THEN
            RAISE EXCEPTION 'A04 user conflict: expected 23P01 exclude_user_time_overlap, got % %', v_state, v_constraint;
        END IF;
        RAISE NOTICE 'A04 user conflict rejected: % %', v_state, v_constraint;
    END;

    -- A04 第 4 步：乙 A01 10-12 与 08-10 相邻，应成功
    INSERT INTO reservations (user_id, seat_id, start_time, end_time)
    VALUES (v_bob, v_seat_a1, '2030-01-01 10:00:00+08', '2030-01-01 12:00:00+08');
    RAISE NOTICE 'A04 adjacent slot inserted';

    -- A04 取消首条后，乙重订原段 08-10
    UPDATE reservations
    SET status = 'CANCELLED', cancelled_at = '2030-01-01 07:00:00+08'
    WHERE id = v_res_a1;
    IF NOT EXISTS (SELECT 1 FROM reservations WHERE id = v_res_a1 AND status = 'CANCELLED') THEN
        RAISE EXCEPTION 'A04 cancel failed';
    END IF;
    INSERT INTO reservations (user_id, seat_id, start_time, end_time)
    VALUES (v_bob, v_seat_a1, '2030-01-01 08:00:00+08', '2030-01-01 10:00:00+08')
    RETURNING id INTO v_res_rebook;
    RAISE NOTICE 'A04 rebook after cancel inserted: %', v_res_rebook;

    RAISE NOTICE 'A03 A04 integrity checks passed';
END $$;

ROLLBACK;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE username IN ('it_user_a', 'it_user_b'))
       OR EXISTS (SELECT 1 FROM study_rooms WHERE building = 'integrity-building' AND name = 'integrity-room')
       OR EXISTS (SELECT 1 FROM reservations WHERE start_time >= '2030-01-01 00:00:00+08' AND start_time < '2030-01-02 00:00:00+08') THEN
        RAISE EXCEPTION 'integrity test data was not rolled back';
    END IF;
END $$;

SELECT
    (SELECT count(*) FROM users WHERE username IN ('it_user_a', 'it_user_b')) AS test_users,
    (SELECT count(*) FROM study_rooms WHERE building = 'integrity-building' AND name = 'integrity-room') AS test_rooms,
    (SELECT count(*) FROM reservations WHERE start_time >= '2030-01-01 00:00:00+08' AND start_time < '2030-01-02 00:00:00+08') AS test_reservations;

SELECT 'A03 A04 integrity checks passed' AS result;
