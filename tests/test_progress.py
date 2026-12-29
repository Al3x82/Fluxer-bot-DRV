import unittest
from drv_progress import profile,board,ranking

class Test(unittest.TestCase):
    def setUp(self):
        self.p={i:dict(display_name=name,drv_id=i,rest=90,today=20,xp=sum(g.values()),games=g) for i,name,g in [
           (1,'Alex',{'arma3':300,'reforger':170}),(2,'Fr3eMan',{'arma3':660,'reforger':10}),
           (3,'Mave',{'arma3':230}),(4,'Pier',{'arma3':930}),(5,'ViperOne',{'arma3':690}),(6,'Gianco',{'arma3':150})]}
        self.cfg=(400,'Europe/Rome',1800,10)
    def test_profile(self):
        s=profile(self.p,1,'xp',self.cfg)
        for word in ('470 XP','#4','380/400','1:30','30 XP'):
            self.assertIn(word,s)
    def test_total(self):
        self.assertEqual(sum(m['xp'] for m in self.p.values()),3140)
        self.assertIn('#3 · Fr3eMan',board(self.p,[]))
    def test_game(self):
        self.assertIn('170 XP',board(self.p,['reforger','1']))
        self.assertNotIn('Fr3eMan',board(self.p,['reforger','1']))
    def test_tie(self):
        self.p[6]['xp']=470
        self.assertEqual([x[0] for x in ranking(self.p)],[1,2,3,4,4,6])
    def test_missing(self):
        self.assertIn('senza profilo',profile(self.p,None,'rank',self.cfg))
    def test_limit(self):
        self.assertIn('Uso',board(self.p,['26']))
