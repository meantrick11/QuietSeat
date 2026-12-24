-- 仅用于已确认的独立空库。统一通过 init.sql 在一个事务内加载。
CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username varchar(32) NOT NULL UNIQUE,
    password_hash text NOT NULL,
    real_name varchar(50) NOT NULL,
    role text NOT NULL CHECK (role IN ('STUDENT', 'ADMIN')),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISABLED')),
    restricted_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE study_rooms (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(100) NOT NULL,
    building varchar(100) NOT NULL,
    floor smallint NOT NULL,
    description text,
    image_url text,
    layout_config jsonb NOT NULL DEFAULT '{}',
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISABLED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (building, floor, name)
);

CREATE TABLE seats (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id bigint NOT NULL REFERENCES study_rooms,
    seat_number varchar(16) NOT NULL,
    position_x integer NOT NULL CHECK (position_x >= 0),
    position_y integer NOT NULL CHECK (position_y >= 0),
    rotation smallint NOT NULL DEFAULT 0 CHECK (rotation IN (0, 90, 180, 270)),
    has_power boolean NOT NULL DEFAULT false,
    is_window boolean NOT NULL DEFAULT false,
    is_quiet boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'MAINTENANCE', 'DISABLED')),
    UNIQUE (room_id, seat_number),
    UNIQUE (room_id, position_x, position_y)
);

-- ISO 周一至周日，未配置的日期不开放。
CREATE TABLE room_schedules (
    room_id bigint NOT NULL REFERENCES study_rooms,
    weekday smallint NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    open_time time NOT NULL,
    close_time time NOT NULL,
    PRIMARY KEY (room_id, weekday),
    CHECK (open_time < close_time)
);

CREATE TABLE room_closures (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id bigint NOT NULL REFERENCES study_rooms,
    start_time timestamptz NOT NULL,
    end_time timestamptz NOT NULL,
    reason text NOT NULL,
    CHECK (start_time < end_time)
);

CREATE TABLE reservations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users,
    seat_id bigint NOT NULL REFERENCES seats,
    start_time timestamptz NOT NULL,
    end_time timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'BOOKED'
        CHECK (status IN ('BOOKED', 'CHECKED_IN', 'COMPLETED', 'CANCELLED', 'NO_SHOW')),
    check_in_time timestamptz,
    check_out_time timestamptz,
    cancelled_at timestamptz,
    cancel_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (end_time - start_time BETWEEN interval '30 minutes' AND interval '4 hours'),
    CHECK ((start_time AT TIME ZONE 'Asia/Shanghai')::date =
           (end_time AT TIME ZONE 'Asia/Shanghai')::date),
    CHECK (extract(epoch FROM start_time) % 1800 = 0 AND extract(epoch FROM end_time) % 1800 = 0),
    CHECK ((status IN ('CHECKED_IN', 'COMPLETED')) = (check_in_time IS NOT NULL)),
    CHECK ((status = 'COMPLETED') = (check_out_time IS NOT NULL)),
    CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL)),
    CHECK (check_in_time >= start_time - interval '10 minutes' AND check_in_time < start_time + interval '15 minutes'),
    CHECK (check_out_time IS NULL OR check_out_time >= start_time),
    CHECK (check_out_time >= check_in_time AND check_out_time <= end_time)
);

CREATE TABLE violations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id bigint NOT NULL UNIQUE REFERENCES reservations,
    type text NOT NULL CHECK (type = 'NO_SHOW'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operator_id bigint REFERENCES users,
    operation text NOT NULL,
    table_name text NOT NULL,
    record_id text NOT NULL,
    old_data jsonb,
    new_data jsonb,
    reason text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users,
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    CHECK (expires_at > created_at)
);
