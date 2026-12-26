-- HR helpdesk demo database.
-- Loaded automatically by the Postgres container on first start
-- (docker-entrypoint-initdb.d). For a manual setup: psql "$DATABASE_URL" -f db/init.sql

create table if not exists employees (
    employee_id     text primary key,
    full_name       text not null,
    department      text not null,
    designation     text not null,
    manager_id      text references employees(employee_id),
    work_email      text not null,
    personal_email  text,
    phone           text,
    location        text,
    date_of_joining date,
    employment_type text default 'full-time'
);

create table if not exists leave_balances (
    employee_id     text not null references employees(employee_id) on delete cascade,
    leave_type      text not null check (leave_type in ('annual', 'sick', 'casual')),
    entitled_days   numeric(5, 1) not null,
    used_days       numeric(5, 1) not null default 0,
    carried_forward numeric(5, 1) not null default 0,
    as_of_date      date not null default current_date,
    primary key (employee_id, leave_type)
);

create table if not exists leave_requests (
    request_id   serial primary key,
    employee_id  text not null references employees(employee_id) on delete cascade,
    leave_type   text not null,
    start_date   date not null,
    end_date     date not null,
    days         numeric(5, 1) not null,
    status       text not null default 'pending',
    submitted_at timestamp not null default now()
);

create sequence if not exists ticket_seq;

create table if not exists tickets (
    ticket_id   text primary key default ('TCK-' || to_char(now(), 'YYMMDD') || '-' || lpad(nextval('ticket_seq')::text, 3, '0')),
    employee_id text not null references employees(employee_id) on delete cascade,
    subject     text not null,
    description text,
    category    text not null default 'general',
    priority    text not null default 'P3',
    status      text not null default 'open',
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

create index if not exists idx_leave_requests_employee on leave_requests(employee_id);
create index if not exists idx_tickets_employee on tickets(employee_id);

-- ---------------------------------------------------------------------------
-- Seed data (fictional employees, clearly fake contact details)
-- ---------------------------------------------------------------------------

insert into employees (employee_id, full_name, department, designation, manager_id, work_email, personal_email, phone, location, date_of_joining, employment_type)
values
    ('E100', 'Ritu Sharma',    'People Operations', 'Head of People Operations', null,   'ritu.sharma@northwind.example',    'ritu.sharma.personal@example.com',  '+91 98200 11223', 'Gurugram',  '2021-03-15', 'full-time'),
    ('E101', 'Aarav Mehta',    'Engineering',       'Senior Software Engineer',  'E100', 'aarav.mehta@northwind.example',    'aarav.m@example.com',               '+91 98765 43210', 'Bengaluru', '2022-07-01', 'full-time'),
    ('E102', 'Priya Nair',     'Customer Support',  'Support Specialist',        'E100', 'priya.nair@northwind.example',     'priya.nair.personal@example.com',   '+91 99887 76655', 'Bengaluru', '2023-01-09', 'full-time'),
    ('E103', 'Rahul Singh',    'Engineering',       'Software Engineer',         'E101', 'rahul.singh@northwind.example',    'rahul.singh@example.com',           '+91 91234 56780', 'Delhi',     '2024-06-17', 'full-time'),
    ('E104', 'Sneha Iyer',     'Product',           'Product Manager',           'E100', 'sneha.iyer@northwind.example',     'sneha.iyer@example.com',            '+91 90123 45678', 'Bengaluru', '2023-11-06', 'full-time'),
    ('E105', 'Vikram Rao',     'IT Infrastructure', 'Systems Engineer',          'E100', 'vikram.rao@northwind.example',     'vikram.rao@example.com',            '+91 98980 12345', 'Hyderabad', '2022-02-21', 'full-time'),
    ('E106', 'Ananya Das',     'Finance',           'Financial Analyst',         'E100', 'ananya.das@northwind.example',     'ananya.das@example.com',            '+91 97654 32109', 'Kolkata',   '2024-08-05', 'full-time'),
    ('E107', 'Karan Malhotra', 'Engineering',       'AI Engineer Intern',        'E101', 'karan.malhotra@northwind.example', 'karan.m@example.com',               '+91 93456 78901', 'Gwalior',   '2026-11-02', 'intern'),
    ('E108', 'Meera Krishnan', 'Sales',             'Account Executive',         'E100', 'meera.krishnan@northwind.example', 'meera.k@example.com',               '+91 94567 89012', 'Mumbai',    '2025-04-14', 'full-time')
on conflict (employee_id) do nothing;

insert into leave_balances (employee_id, leave_type, entitled_days, used_days, carried_forward, as_of_date)
values
    ('E101', 'annual', 24, 11, 3, '2026-12-01'),
    ('E101', 'sick',   12,  4, 0, '2026-12-01'),
    ('E101', 'casual',  8,  6, 0, '2026-12-01'),
    ('E102', 'annual', 24,  9, 2, '2026-12-01'),
    ('E102', 'sick',   12,  2, 0, '2026-12-01'),
    ('E102', 'casual',  8,  3, 0, '2026-12-01'),
    ('E103', 'annual', 24, 18, 0, '2026-12-01'),
    ('E103', 'sick',   12,  1, 0, '2026-12-01'),
    ('E103', 'casual',  8,  7, 0, '2026-12-01'),
    ('E104', 'annual', 24,  6, 5, '2026-12-01'),
    ('E104', 'sick',   12,  0, 0, '2026-12-01'),
    ('E104', 'casual',  8,  2, 0, '2026-12-01'),
    ('E105', 'annual', 24, 15, 1, '2026-12-01'),
    ('E105', 'sick',   12,  6, 0, '2026-12-01'),
    ('E105', 'casual',  8,  0, 0, '2026-12-01'),
    ('E106', 'annual', 24,  4, 2, '2026-12-01'),
    ('E106', 'sick',   12,  3, 0, '2026-12-01'),
    ('E106', 'casual',  8,  1, 0, '2026-12-01'),
    ('E107', 'annual',  8,  2, 0, '2026-12-01'),
    ('E107', 'sick',    6,  0, 0, '2026-12-01'),
    ('E107', 'casual',  4,  1, 0, '2026-12-01'),
    ('E108', 'annual', 24, 20, 0, '2026-12-01'),
    ('E108', 'sick',   12,  5, 0, '2026-12-01'),
    ('E108', 'casual',  8,  4, 0, '2026-12-01')
on conflict (employee_id, leave_type) do nothing;

insert into leave_requests (employee_id, leave_type, start_date, end_date, days, status, submitted_at)
values
    ('E102', 'annual', '2026-12-21', '2026-12-24', 4, 'approved', '2026-12-08 10:12:00+05:30'),
    ('E102', 'casual', '2026-11-13', '2026-11-13', 1, 'approved', '2026-11-11 09:40:00+05:30'),
    ('E103', 'annual', '2027-01-05', '2027-01-09', 5, 'pending',  '2026-12-19 17:05:00+05:30'),
    ('E101', 'sick',   '2026-12-02', '2026-12-03', 2, 'approved', '2026-12-02 08:55:00+05:30'),
    ('E108', 'annual', '2026-12-28', '2026-12-31', 4, 'pending',  '2026-12-22 12:30:00+05:30')
on conflict do nothing;

insert into tickets (employee_id, subject, description, category, priority, status, created_at)
values
    ('E102', 'VPN drops every 20 minutes', 'VPN disconnects repeatedly from home network since Monday.', 'network', 'P2', 'in_progress', '2026-12-22 09:15:00+05:30'),
    ('E103', 'Need admin rights for Docker', 'Requesting temporary local admin to install Docker Desktop.', 'software', 'P4', 'resolved', '2026-12-15 14:20:00+05:30'),
    ('E105', 'Laptop battery swelling', 'Battery on the ThinkPad is swelling; device raised for replacement.', 'hardware', 'P2', 'open', '2026-12-24 11:05:00+05:30'),
    ('E108', 'Salesforce access for new region', 'Needs read access to the APAC pipeline for the new territory.', 'access', 'P3', 'open', '2026-12-23 16:45:00+05:30')
on conflict do nothing;
