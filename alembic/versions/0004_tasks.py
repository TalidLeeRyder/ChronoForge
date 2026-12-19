from alembic import op

revision = "0004_tasks"
down_revision = "0003_memory"


def upgrade():
    op.execute("""CREATE TABLE tasks (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	project VARCHAR(128) NOT NULL, 
	owner VARCHAR(128) NOT NULL, 
	kind VARCHAR(128) NOT NULL, 
	business VARCHAR(128) NOT NULL, 
	payload JSON, 
	status VARCHAR, 
	attempt INTEGER, 
	lease VARCHAR, 
	expires FLOAT, 
	result JSON, 
	error TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (project, kind, business)
)""")
    op.execute("""CREATE INDEX ix_tasks_status ON tasks (status)""")
    op.execute("""CREATE TABLE task_events (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	task VARCHAR(128) NOT NULL, 
	kind VARCHAR(128) NOT NULL, 
	attempt INTEGER, 
	info JSON, 
	PRIMARY KEY (id)
)""")


def downgrade():
    op.drop_table("task_events")
    op.drop_table("tasks")
