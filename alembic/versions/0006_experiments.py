from alembic import op

revision = "0006_experiments"
down_revision = "0005_outbox"


def upgrade():
    op.execute("""CREATE TABLE datasets (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	project VARCHAR(128) NOT NULL, 
	digest VARCHAR(128) NOT NULL, 
	name TEXT, 
	profile JSON, 
	PRIMARY KEY (id), 
	UNIQUE (project, digest)
)""")
    op.execute("""CREATE TABLE plans (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	project VARCHAR(128) NOT NULL, 
	dataset VARCHAR(128) NOT NULL, 
	protocol JSON, 
	status VARCHAR(128) NOT NULL, 
	parent VARCHAR, 
	round INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (parent)
)""")
    op.execute("""CREATE TABLE experiments (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	project VARCHAR(128) NOT NULL, 
	plan VARCHAR(128) NOT NULL, 
	task VARCHAR, 
	records JSON, 
	report JSON, 
	PRIMARY KEY (id), 
	UNIQUE (task)
)""")


def downgrade():
    op.drop_table("experiments")
    op.drop_table("plans")
    op.drop_table("datasets")
