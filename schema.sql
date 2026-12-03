-- QuePrint PostgreSQL schema (generated from app/models.py).
-- The API creates these tables automatically on first start; use this file to review or create them manually.

CREATE TABLE settings (
	key VARCHAR(60) NOT NULL,
	value TEXT NOT NULL,
	PRIMARY KEY (key)
);


CREATE TABLE users (
	id SERIAL NOT NULL,
	email VARCHAR(255) NOT NULL,
	full_name VARCHAR(120) NOT NULL,
	password_hash VARCHAR(255) NOT NULL,
	role VARCHAR(20) NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_users_role CHECK (role IN ('customer','staff','admin'))
);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE TABLE print_jobs (
	id SERIAL NOT NULL,
	tracking_code VARCHAR(16) NOT NULL,
	customer_id INTEGER NOT NULL,
	original_name VARCHAR(255) NOT NULL,
	stored_name VARCHAR(80) NOT NULL,
	print_name VARCHAR(80) NOT NULL,
	file_size INTEGER NOT NULL,
	page_count INTEGER NOT NULL,
	paper_size VARCHAR(20) NOT NULL,
	color_mode VARCHAR(10) NOT NULL,
	sides VARCHAR(10) NOT NULL,
	copies INTEGER NOT NULL,
	binding VARCHAR(30) NOT NULL,
	notes VARCHAR(500),
	pickup_at TIMESTAMP WITH TIME ZONE,
	total_cost NUMERIC(10, 2),
	status VARCHAR(20) NOT NULL,
	error_message TEXT,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	confirmed_at TIMESTAMP WITH TIME ZONE,
	started_at TIMESTAMP WITH TIME ZONE,
	ready_at TIMESTAMP WITH TIME ZONE,
	completed_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	CONSTRAINT ck_jobs_status CHECK (status IN ('draft','pending','processing','ready','completed','cancelled','failed')),
	CONSTRAINT ck_jobs_copies CHECK (copies BETWEEN 1 AND 500),
	FOREIGN KEY(customer_id) REFERENCES users (id)
);

CREATE INDEX ix_jobs_queue ON print_jobs (status, confirmed_at, id);
CREATE INDEX ix_print_jobs_customer_id ON print_jobs (customer_id);
CREATE UNIQUE INDEX ix_print_jobs_tracking_code ON print_jobs (tracking_code);

CREATE TABLE notifications (
	id SERIAL NOT NULL,
	user_id INTEGER NOT NULL,
	job_id INTEGER,
	message VARCHAR(300) NOT NULL,
	is_read BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id),
	FOREIGN KEY(job_id) REFERENCES print_jobs (id) ON DELETE SET NULL
);

CREATE INDEX ix_notifications_user_id ON notifications (user_id);
