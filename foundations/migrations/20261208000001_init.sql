-- migrate:up
-- PeopleDesk serves one company (no tenants in M1). Payslips live in the
-- payroll system (mocks/payroll), not here.

create table employees (
    id          text primary key,
    name        text not null,
    email       text not null unique,
    role        text not null check (role in ('employee', 'manager', 'hr_admin')),
    manager_id  text references employees (id),
    hired_on    date not null
);

create table leave_balances (
    employee_id text not null references employees (id),
    leave_type  text not null check (leave_type in ('casual', 'sick', 'earned')),
    days        numeric(5, 1) not null check (days >= 0),
    primary key (employee_id, leave_type)
);

create table leave_requests (
    id          bigint generated always as identity primary key,
    employee_id text not null references employees (id),
    leave_type  text not null check (leave_type in ('casual', 'sick', 'earned')),
    start_date  date not null,
    end_date    date not null check (end_date >= start_date),
    days        numeric(5, 1) not null check (days > 0),
    reason      text,
    status      text not null default 'pending'
                check (status in ('pending', 'approved', 'rejected', 'cancelled')),
    created_at  timestamptz not null default now()
);

create table holidays (
    day   date primary key,
    name  text not null
);

create table onboarding_runs (
    id             uuid primary key,
    new_hire_name  text not null,
    start_date     date not null,
    status         text not null default 'running'
                   check (status in ('running', 'completed', 'failed', 'cancelled')),
    steps_done     int not null default 0,
    steps_total    int not null,
    requested_by   text not null references employees (id),
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);

-- migrate:down
drop table onboarding_runs;
drop table holidays;
drop table leave_requests;
drop table leave_balances;
drop table employees;
