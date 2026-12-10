import unittest
from datetime import datetime
from sqlalchemy import create_engine, inspect, select, update
from sqlalchemy.orm import Session
from bot.database.models import Base, User, MessageLog, SavedMessage, PersonalLink, QuietHours, OutgoingJob
from bot.services.v4_rules import in_quiet,parse_clock,parse_poll,allowed_role
from bot.utils.i18n import TEXT

class Rules(unittest.TestCase):
    def test_quiet_overnight(self):
        self.assertTrue(in_quiet(1320,420,datetime(2026,1,1,23,59)))
        self.assertTrue(in_quiet(1320,420,datetime(2026,1,1,6,59)))
        self.assertFalse(in_quiet(1320,420,datetime(2026,1,1,7,0)))
    def test_quiet_daytime(self):
        self.assertTrue(in_quiet(480,600,datetime(2026,1,1,8,0)))
        self.assertFalse(in_quiet(480,600,datetime(2026,1,1,10,0)))
    def test_clock(self):
        self.assertEqual(parse_clock('22:30'),1350)
        for invalid in ['24:00','12:60','wrong','-1:00']:
            with self.assertRaises(ValueError): parse_clock(invalid)
    def test_poll(self):
        self.assertEqual(parse_poll('Question | A | B'),('Question',['A','B']))
        for invalid in ['Q | A','Q | A | A','Q | | B']:
            with self.assertRaises(ValueError): parse_poll(invalid)
    def test_permissions(self):
        self.assertTrue(allowed_role('owner','broadcast'))
        self.assertTrue(allowed_role('moderator','ban'))
        self.assertFalse(allowed_role('moderator','broadcast'))
        self.assertTrue(allowed_role('analyst','stats'))
        self.assertFalse(allowed_role('analyst','user'))
        self.assertTrue(allowed_role('support','report'))
        self.assertFalse(allowed_role('support','ban'))
        self.assertFalse(allowed_role(None,'home'))
    def test_translation(self):
        for lang in ['ru','uk','en']:
            self.assertIn('v4_more',TEXT[lang]); self.assertIn('УС',TEXT[lang]['menu'])

class Database(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:')
        # Simulate the old database before upgrade.
        old=[table for table in Base.metadata.sorted_tables if not table.name.endswith('_v4')]
        Base.metadata.create_all(self.engine,tables=old)
        with Session(self.engine) as s: s.add(User(id=123,consented=True)); s.commit()
        Base.metadata.create_all(self.engine)
    def tearDown(self): self.engine.dispose()
    def test_additive_migration(self):
        self.assertIn('outgoing_jobs_v4',inspect(self.engine).get_table_names())
        with Session(self.engine) as s: self.assertTrue(s.get(User,123).consented)
    def test_queue_claim_once(self):
        with Session(self.engine) as s:
            job=OutgoingJob(sender_id=123,recipient_id=456,channel_id=-1005943478668,payload='{}',status='queued',due_at=datetime.utcnow()); s.add(job); s.commit(); jid=job.id
            stmt=update(OutgoingJob).where(OutgoingJob.id==jid,OutgoingJob.status=='queued').values(status='sending')
            self.assertEqual(s.execute(stmt).rowcount,1); s.commit()
            self.assertEqual(s.execute(stmt).rowcount,0); s.commit()
    def test_saved_ownership(self):
        with Session(self.engine) as s:
            log=MessageLog(sender_id=456,recipient_id=123,telegram_message_id=1,content_type='text',text='Hello'); s.add(log); s.commit(); lid=log.id
            s.add(SavedMessage(user_id=123,log_id=lid,favorite=True,pinned=True)); s.commit()
            self.assertIsNone(s.get(SavedMessage,(999,lid)))
            self.assertTrue(s.get(SavedMessage,(123,lid)).pinned)
    def test_persistent_links_and_quiet(self):
        with Session(self.engine) as s:
            s.add_all([PersonalLink(token='a',user_id=123,label='A'),PersonalLink(token='b',user_id=123,label='B'),QuietHours(user_id=123,start=1320,end=420)]); s.commit()
        with Session(self.engine) as s:
            self.assertEqual(len(s.scalars(select(PersonalLink).where(PersonalLink.user_id==123)).all()),2)
            self.assertEqual(s.get(QuietHours,123).end,420)

if __name__=='__main__': unittest.main()
