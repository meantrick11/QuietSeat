-- 预约状态机守卫与更新时间维护触发器。可重复执行，不修改既有表结构。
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
