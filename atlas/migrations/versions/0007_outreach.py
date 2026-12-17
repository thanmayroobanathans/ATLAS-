"""outreach intelligence: campaigns, organisations, contacts, hypotheses, drafts, suppressions, settings

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

JT = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')
TS = sa.DateTime(timezone=True)


def _id():
    return sa.Column('id', sa.Integer(), primary_key=True)


def _user():
    return sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)


def upgrade() -> None:
    op.create_table('outreach_campaigns', _id(), _user(), sa.Column('name', sa.String(200), nullable=False), sa.Column('goal', sa.Text(), nullable=False),
                    sa.Column('spec', JT, nullable=False), sa.Column('created_at', TS, nullable=False))
    op.create_index('ix_outreach_campaigns_user_id', 'outreach_campaigns', ['user_id'])
    op.create_table('outreach_orgs', _id(), _user(),
                    sa.Column('campaign_id', sa.Integer(), sa.ForeignKey('outreach_campaigns.id', ondelete='SET NULL'), nullable=True),
                    sa.Column('company_id', sa.Integer(), sa.ForeignKey('companies.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('kind', sa.String(20), nullable=False), sa.Column('status', sa.String(20), nullable=False), sa.Column('facts', JT, nullable=False),
                    sa.Column('relevance', JT, nullable=False), sa.Column('discovered_via', JT, nullable=False), sa.Column('last_checked', TS, nullable=True),
                    sa.Column('created_at', TS, nullable=False), sa.UniqueConstraint('user_id', 'company_id'))
    op.create_index('ix_outreach_orgs_user_id', 'outreach_orgs', ['user_id'])
    op.create_index('ix_outreach_orgs_campaign_id', 'outreach_orgs', ['campaign_id'])
    op.create_index('ix_outreach_orgs_company_id', 'outreach_orgs', ['company_id'])
    op.create_table('outreach_contacts', _id(), _user(),
                    sa.Column('org_id', sa.Integer(), sa.ForeignKey('outreach_orgs.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('name', sa.String(200), nullable=False), sa.Column('role', sa.String(200), nullable=False), sa.Column('role_kind', sa.String(30), nullable=False),
                    sa.Column('email', sa.String(320), nullable=False), sa.Column('channel_type', sa.String(20), nullable=False), sa.Column('channel_url', sa.String(1000), nullable=False),
                    sa.Column('source_url', sa.String(1000), nullable=False), sa.Column('quote', sa.Text(), nullable=False), sa.Column('verification', sa.String(20), nullable=False),
                    sa.Column('checked_at', TS, nullable=False), sa.Column('suppressed', sa.Boolean(), nullable=False), sa.Column('dedupe_key', sa.String(400), nullable=False),
                    sa.UniqueConstraint('user_id', 'dedupe_key'))
    op.create_index('ix_outreach_contacts_user_id', 'outreach_contacts', ['user_id'])
    op.create_index('ix_outreach_contacts_org_id', 'outreach_contacts', ['org_id'])
    op.create_table('outreach_hypotheses', _id(), _user(),
                    sa.Column('org_id', sa.Integer(), sa.ForeignKey('outreach_orgs.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('kind', sa.String(30), nullable=False), sa.Column('statement', sa.Text(), nullable=False), sa.Column('org_evidence', JT, nullable=False),
                    sa.Column('user_evidence', JT, nullable=False), sa.Column('strength', sa.String(10), nullable=False), sa.Column('created_at', TS, nullable=False),
                    sa.UniqueConstraint('user_id', 'org_id', 'kind'))
    op.create_index('ix_outreach_hypotheses_user_id', 'outreach_hypotheses', ['user_id'])
    op.create_index('ix_outreach_hypotheses_org_id', 'outreach_hypotheses', ['org_id'])
    op.create_table('outreach_drafts', _id(), _user(),
                    sa.Column('campaign_id', sa.Integer(), sa.ForeignKey('outreach_campaigns.id', ondelete='SET NULL'), nullable=True),
                    sa.Column('org_id', sa.Integer(), sa.ForeignKey('outreach_orgs.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('contact_id', sa.Integer(), sa.ForeignKey('outreach_contacts.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('hypothesis_id', sa.Integer(), sa.ForeignKey('outreach_hypotheses.id', ondelete='SET NULL'), nullable=True),
                    sa.Column('channel', sa.String(10), nullable=False), sa.Column('to_addr', sa.String(320), nullable=False), sa.Column('subject', sa.String(300), nullable=False),
                    sa.Column('body', sa.Text(), nullable=False), sa.Column('evidence', JT, nullable=False),
                    sa.Column('follow_up_of', sa.Integer(), sa.ForeignKey('outreach_drafts.id', ondelete='SET NULL'), nullable=True),
                    sa.Column('status', sa.String(20), nullable=False), sa.Column('approved_at', TS, nullable=True), sa.Column('approved_hash', sa.String(64), nullable=False),
                    sa.Column('gmail_draft_id', sa.String(200), nullable=False), sa.Column('gmail_message_id', sa.String(200), nullable=False), sa.Column('gmail_thread_id', sa.String(200), nullable=False),
                    sa.Column('sent_at', TS, nullable=True), sa.Column('send_error', sa.Text(), nullable=False), sa.Column('reply_state', sa.String(20), nullable=False),
                    sa.Column('outcome', sa.String(30), nullable=False), sa.Column('reply_note', sa.Text(), nullable=False), sa.Column('replied_at', TS, nullable=True),
                    sa.Column('created_at', TS, nullable=False), sa.Column('updated_at', TS, nullable=False))
    for c in ('user_id', 'campaign_id', 'org_id', 'contact_id', 'status'):
        op.create_index(f'ix_outreach_drafts_{c}', 'outreach_drafts', [c])
    op.create_table('outreach_suppressions', _id(), _user(), sa.Column('kind', sa.String(10), nullable=False), sa.Column('value', sa.String(320), nullable=False),
                    sa.Column('reason', sa.String(300), nullable=False), sa.Column('created_at', TS, nullable=False), sa.UniqueConstraint('user_id', 'kind', 'value'))
    op.create_index('ix_outreach_suppressions_user_id', 'outreach_suppressions', ['user_id'])
    op.create_table('outreach_settings', sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
                    sa.Column('daily_cap', sa.Integer(), nullable=False), sa.Column('per_org_cap', sa.Integer(), nullable=False), sa.Column('min_gap_seconds', sa.Integer(), nullable=False),
                    sa.Column('kill_switch', sa.Boolean(), nullable=False), sa.Column('sender_name', sa.String(200), nullable=False), sa.Column('optout_line', sa.Text(), nullable=False),
                    sa.Column('gmail', JT, nullable=False))


def downgrade() -> None:
    for t in ('outreach_settings', 'outreach_suppressions', 'outreach_drafts', 'outreach_hypotheses', 'outreach_contacts', 'outreach_orgs', 'outreach_campaigns'):
        op.drop_table(t)
