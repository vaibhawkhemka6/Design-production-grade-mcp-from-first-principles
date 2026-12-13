-- migrate:up
-- Demo data: one company, four people, Indian public holidays for 2026-2027.

insert into employees (id, name, email, role, manager_id, hired_on) values
    ('E003', 'Arjun Mehta',  'arjun@peopledesk.example', 'manager',  null,   '2021-04-01'),
    ('E002', 'Meera Iyer',   'meera@peopledesk.example', 'hr_admin', null,   '2020-01-15'),
    ('E001', 'Ravi Kumar',   'ravi@peopledesk.example',  'employee', 'E003', '2023-07-10'),
    ('E004', 'Sara Thomas',  'sara@peopledesk.example',  'employee', 'E003', '2024-02-01');

insert into leave_balances (employee_id, leave_type, days) values
    ('E001', 'casual', 6), ('E001', 'sick', 8), ('E001', 'earned', 4),
    ('E002', 'casual', 8), ('E002', 'sick', 8), ('E002', 'earned', 15),
    ('E003', 'casual', 7), ('E003', 'sick', 8), ('E003', 'earned', 12),
    ('E004', 'casual', 8), ('E004', 'sick', 8), ('E004', 'earned', 2);

insert into holidays (day, name) values
    ('2026-01-26', 'Republic Day'),
    ('2026-03-04', 'Holi'),
    ('2026-08-15', 'Independence Day'),
    ('2026-10-02', 'Gandhi Jayanti'),
    ('2026-11-09', 'Diwali'),
    ('2026-12-25', 'Christmas'),
    ('2027-01-01', 'New Year''s Day'),
    ('2027-01-26', 'Republic Day'),
    ('2027-08-16', 'Independence Day (observed)'),
    ('2027-12-25', 'Christmas');

-- migrate:down
delete from holidays;
delete from leave_balances;
delete from employees;
