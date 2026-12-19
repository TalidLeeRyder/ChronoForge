from alembic import op

revision = "0007_hypotheses"
down_revision = "0006_experiments"


def upgrade():
    op.execute("""CREATE TABLE hypotheses (
	id VARCHAR(64) NOT NULL, 
	created FLOAT NOT NULL, 
	project VARCHAR(128) NOT NULL, 
	plan VARCHAR, 
	statement TEXT, 
	status VARCHAR(128) NOT NULL, 
	evidence JSON, 
	PRIMARY KEY (id), 
	UNIQUE (plan)
)""")


def downgrade():
    op.drop_table("hypotheses")
