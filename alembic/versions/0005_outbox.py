from alembic import op

revision = "0005_outbox"
down_revision = "0004_tasks"


def upgrade():
    op.execute("""CREATE TABLE outbox (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	task VARCHAR, 
	due FLOAT, 
	sent INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (task)
)""")
    op.execute("""CREATE INDEX ix_outbox_due ON outbox (due)""")


def downgrade():
    op.drop_table("outbox")
