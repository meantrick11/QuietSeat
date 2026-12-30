-- 预约状态机守卫、更新时间维护与审计日志触发器。可重复执行，不修改既有表结构。
CREATE OR REPLACE FUNCTION guard_reservation_transition()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status IN ('COMPLETED', 'CANCELLED', 'NO_SHOW') THEN
        RAISE EXCEPTION '终态预约不可修改' USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.status <> OLD.status AND NOT (
        (OLD.status = 'BOOKED' AND NEW.status IN ('CHECKED_IN', 'CANCELLED', 'NO_SHOW'))
        OR (OLD.status = 'CHECKED_IN' AND NEW.status = 'COMPLETED')
    ) THEN
        RAISE EXCEPTION '预约状态不允许从 % 变更为 %', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
        NEW.updated_at := now();
    END IF;
    RETURN NEW;
END;
$$;

-- 审计上下文校验与白名单写入。
-- 事务局部设置：quietseat.actor_role（ADMIN/STUDENT/SYSTEM）、quietseat.operator_id、
-- quietseat.audit_reason。缺失或非法上下文、角色与用户不匹配、业务归属不符时拒绝写入。
CREATE OR REPLACE FUNCTION write_audit_log()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_role text := btrim(coalesce(current_setting('quietseat.actor_role', true), ''));
    v_operator text := btrim(coalesce(current_setting('quietseat.operator_id', true), ''));
    v_reason text := btrim(coalesce(current_setting('quietseat.audit_reason', true), ''));
    v_operator_id bigint;
    v_record_id text;
    v_old_full jsonb;
    v_new_full jsonb;
    v_old jsonb;
    v_new jsonb;
BEGIN
    IF v_role NOT IN ('ADMIN', 'STUDENT', 'SYSTEM') THEN
        RAISE EXCEPTION '审计上下文缺少有效的操作者角色' USING ERRCODE = 'check_violation';
    END IF;
    IF v_reason = '' THEN
        RAISE EXCEPTION '审计上下文缺少操作原因' USING ERRCODE = 'check_violation';
    END IF;

    IF v_role = 'SYSTEM' THEN
        IF v_operator <> '' THEN
            RAISE EXCEPTION '系统审计上下文的操作者必须为空' USING ERRCODE = 'check_violation';
        END IF;
        v_operator_id := NULL;
    ELSE
        IF v_operator !~ '^[0-9]{1,18}$' THEN
            RAISE EXCEPTION '审计上下文缺少有效的操作者编号' USING ERRCODE = 'check_violation';
        END IF;
        v_operator_id := v_operator::bigint;
        IF NOT EXISTS (
            SELECT 1 FROM users u WHERE u.id = v_operator_id AND u.role = v_role
        ) THEN
            RAISE EXCEPTION '审计上下文操作者与角色不匹配' USING ERRCODE = 'check_violation';
        END IF;
    END IF;

    -- 业务归属：空间维护与用户限制只允许管理员或系统初始化；
    -- 预约允许管理员、系统或仅操作本人预约的学生；违约记录仅允许系统写入。
    IF TG_TABLE_NAME IN ('study_rooms', 'seats', 'room_schedules', 'room_closures', 'users') THEN
        IF v_role = 'STUDENT' THEN
            RAISE EXCEPTION '学生上下文无权执行空间维护或用户限制操作' USING ERRCODE = 'check_violation';
        END IF;
    ELSIF TG_TABLE_NAME = 'violations' THEN
        IF v_role <> 'SYSTEM' THEN
            RAISE EXCEPTION '违约记录仅允许系统结算上下文写入' USING ERRCODE = 'check_violation';
        END IF;
    ELSIF TG_TABLE_NAME = 'reservations' THEN
        IF v_role = 'STUDENT' THEN
            IF TG_OP = 'INSERT' AND NEW.user_id IS DISTINCT FROM v_operator_id THEN
                RAISE EXCEPTION '学生上下文只能操作本人预约' USING ERRCODE = 'check_violation';
            ELSIF TG_OP = 'UPDATE' AND (
                OLD.user_id IS DISTINCT FROM v_operator_id OR NEW.user_id IS DISTINCT FROM v_operator_id
            ) THEN
                RAISE EXCEPTION '学生上下文只能操作本人预约' USING ERRCODE = 'check_violation';
            ELSIF TG_OP = 'DELETE' AND OLD.user_id IS DISTINCT FROM v_operator_id THEN
                RAISE EXCEPTION '学生上下文只能操作本人预约' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
    END IF;

    -- 按表构造显式白名单。users 仅在 restricted_until 变化时记录。
    IF TG_TABLE_NAME = 'users' THEN
        IF TG_OP <> 'UPDATE' THEN
            RETURN NULL;
        END IF;
        v_record_id := NEW.id::text;
        v_old_full := jsonb_build_object('restricted_until', OLD.restricted_until);
        v_new_full := jsonb_build_object('restricted_until', NEW.restricted_until);
    ELSIF TG_TABLE_NAME = 'study_rooms' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.id::text;
            v_old_full := jsonb_build_object(
                'name', OLD.name, 'building', OLD.building, 'floor', OLD.floor,
                'description', OLD.description, 'status', OLD.status
            );
        ELSE
            v_record_id := NEW.id::text;
            v_new_full := jsonb_build_object(
                'name', NEW.name, 'building', NEW.building, 'floor', NEW.floor,
                'description', NEW.description, 'status', NEW.status
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'name', OLD.name, 'building', OLD.building, 'floor', OLD.floor,
                    'description', OLD.description, 'status', OLD.status
                );
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'seats' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.id::text;
            v_old_full := jsonb_build_object(
                'room_id', OLD.room_id, 'seat_number', OLD.seat_number,
                'position_x', OLD.position_x, 'position_y', OLD.position_y,
                'rotation', OLD.rotation, 'has_power', OLD.has_power,
                'is_window', OLD.is_window, 'is_quiet', OLD.is_quiet, 'status', OLD.status
            );
        ELSE
            v_record_id := NEW.id::text;
            v_new_full := jsonb_build_object(
                'room_id', NEW.room_id, 'seat_number', NEW.seat_number,
                'position_x', NEW.position_x, 'position_y', NEW.position_y,
                'rotation', NEW.rotation, 'has_power', NEW.has_power,
                'is_window', NEW.is_window, 'is_quiet', NEW.is_quiet, 'status', NEW.status
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'room_id', OLD.room_id, 'seat_number', OLD.seat_number,
                    'position_x', OLD.position_x, 'position_y', OLD.position_y,
                    'rotation', OLD.rotation, 'has_power', OLD.has_power,
                    'is_window', OLD.is_window, 'is_quiet', OLD.is_quiet, 'status', OLD.status
                );
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'room_schedules' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.room_id::text || ':' || OLD.weekday::text;
            v_old_full := jsonb_build_object(
                'room_id', OLD.room_id, 'weekday', OLD.weekday,
                'open_time', OLD.open_time, 'close_time', OLD.close_time
            );
        ELSE
            v_record_id := NEW.room_id::text || ':' || NEW.weekday::text;
            v_new_full := jsonb_build_object(
                'room_id', NEW.room_id, 'weekday', NEW.weekday,
                'open_time', NEW.open_time, 'close_time', NEW.close_time
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'room_id', OLD.room_id, 'weekday', OLD.weekday,
                    'open_time', OLD.open_time, 'close_time', OLD.close_time
                );
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'room_closures' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.id::text;
            v_old_full := jsonb_build_object(
                'room_id', OLD.room_id, 'start_time', OLD.start_time, 'end_time', OLD.end_time
            );
        ELSE
            v_record_id := NEW.id::text;
            v_new_full := jsonb_build_object(
                'room_id', NEW.room_id, 'start_time', NEW.start_time, 'end_time', NEW.end_time
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'room_id', OLD.room_id, 'start_time', OLD.start_time, 'end_time', OLD.end_time
                );
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'reservations' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.id::text;
            v_old_full := jsonb_build_object(
                'user_id', OLD.user_id, 'seat_id', OLD.seat_id,
                'start_time', OLD.start_time, 'end_time', OLD.end_time,
                'status', OLD.status, 'check_in_time', OLD.check_in_time,
                'check_out_time', OLD.check_out_time, 'cancelled_at', OLD.cancelled_at,
                'cancel_reason', OLD.cancel_reason
            );
        ELSE
            v_record_id := NEW.id::text;
            v_new_full := jsonb_build_object(
                'user_id', NEW.user_id, 'seat_id', NEW.seat_id,
                'start_time', NEW.start_time, 'end_time', NEW.end_time,
                'status', NEW.status, 'check_in_time', NEW.check_in_time,
                'check_out_time', NEW.check_out_time, 'cancelled_at', NEW.cancelled_at,
                'cancel_reason', NEW.cancel_reason
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'user_id', OLD.user_id, 'seat_id', OLD.seat_id,
                    'start_time', OLD.start_time, 'end_time', OLD.end_time,
                    'status', OLD.status, 'check_in_time', OLD.check_in_time,
                    'check_out_time', OLD.check_out_time, 'cancelled_at', OLD.cancelled_at,
                    'cancel_reason', OLD.cancel_reason
                );
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'violations' THEN
        IF TG_OP = 'DELETE' THEN
            v_record_id := OLD.id::text;
            v_old_full := jsonb_build_object(
                'reservation_id', OLD.reservation_id, 'type', OLD.type, 'created_at', OLD.created_at
            );
        ELSE
            v_record_id := NEW.id::text;
            v_new_full := jsonb_build_object(
                'reservation_id', NEW.reservation_id, 'type', NEW.type, 'created_at', NEW.created_at
            );
            IF TG_OP = 'UPDATE' THEN
                v_old_full := jsonb_build_object(
                    'reservation_id', OLD.reservation_id, 'type', OLD.type, 'created_at', OLD.created_at
                );
            END IF;
        END IF;
    ELSE
        RAISE EXCEPTION '未登记审计规则的数据表: %', TG_TABLE_NAME USING ERRCODE = 'check_violation';
    END IF;

    IF TG_OP = 'INSERT' THEN
        v_old := NULL;
        v_new := v_new_full;
    ELSIF TG_OP = 'DELETE' THEN
        v_old := v_old_full;
        v_new := NULL;
    ELSE
        SELECT
            coalesce(jsonb_object_agg(field_name, v_old_full -> field_name), '{}'::jsonb),
            coalesce(jsonb_object_agg(field_name, v_new_full -> field_name), '{}'::jsonb)
        INTO v_old, v_new
        FROM jsonb_object_keys(v_old_full) AS changed(field_name)
        WHERE (v_old_full -> field_name) IS DISTINCT FROM (v_new_full -> field_name);
        IF v_old = '{}'::jsonb THEN
            RETURN NULL;
        END IF;
    END IF;

    INSERT INTO audit_logs (operator_id, operation, table_name, record_id, old_data, new_data, reason)
    VALUES (v_operator_id, TG_OP, TG_TABLE_NAME, v_record_id, v_old, v_new, v_reason);
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS reservations_state_guard ON reservations;
CREATE TRIGGER reservations_state_guard
BEFORE UPDATE ON reservations
FOR EACH ROW EXECUTE FUNCTION guard_reservation_transition();

DROP TRIGGER IF EXISTS reservations_updated_at ON reservations;
CREATE TRIGGER reservations_updated_at
BEFORE UPDATE ON reservations
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS users_updated_at ON users;
CREATE TRIGGER users_updated_at
BEFORE UPDATE ON users
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS audit_users ON users;
CREATE TRIGGER audit_users
AFTER UPDATE ON users
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_study_rooms ON study_rooms;
CREATE TRIGGER audit_study_rooms
AFTER INSERT OR UPDATE OR DELETE ON study_rooms
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_seats ON seats;
CREATE TRIGGER audit_seats
AFTER INSERT OR UPDATE OR DELETE ON seats
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_room_schedules ON room_schedules;
CREATE TRIGGER audit_room_schedules
AFTER INSERT OR UPDATE OR DELETE ON room_schedules
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_room_closures ON room_closures;
CREATE TRIGGER audit_room_closures
AFTER INSERT OR UPDATE OR DELETE ON room_closures
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_reservations ON reservations;
CREATE TRIGGER audit_reservations
AFTER INSERT OR UPDATE OR DELETE ON reservations
FOR EACH ROW EXECUTE FUNCTION write_audit_log();

DROP TRIGGER IF EXISTS audit_violations ON violations;
CREATE TRIGGER audit_violations
AFTER INSERT OR UPDATE OR DELETE ON violations
FOR EACH ROW EXECUTE FUNCTION write_audit_log();
