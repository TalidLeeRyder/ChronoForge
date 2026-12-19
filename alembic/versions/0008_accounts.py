from alembic import op

revision = "0008_accounts"
down_revision = "0007_hypotheses"


def upgrade():
    op.execute("""CREATE TABLE account_limits (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	owner VARCHAR, 
	disabled BOOLEAN, 
	requests INTEGER, 
	tokens INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (owner)
)""")
    op.execute("""CREATE TABLE daily_usage (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	owner VARCHAR(128) NOT NULL, 
	day VARCHAR(128) NOT NULL, 
	requests INTEGER, 
	tokens INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (owner, day)
)""")


def downgrade():
    op.drop_table("daily_usage")
    op.drop_table("account_limits")
