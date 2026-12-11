import pathlib
import sys
import unittest

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"local-ai"))
from generate_cast import make_options

class CastTests(unittest.TestCase):
    def setUp(self):
        self.project={"version":2,"characters":[{"name":"Arjun","age":"Adult","clothes":"Blue jacket"},{"name":"Meera","hair":"Black","clothes":"Green kurta"}]}
    def test_multiple_cast_candidates(self):
        result=make_options(self.project,4)
        self.assertEqual(len(result),8)
        self.assertEqual(len(set(x["file"] for x in result)),8)
        self.assertEqual(len(set(x["character_id"] for x in result)),2)
        self.assertEqual(result,make_options(self.project,4))
        self.assertIn("Blue jacket",result[0]["prompt"])
    def test_pose_and_emotion(self):
        a=make_options(self.project,1)
        b=make_options(self.project,1,pose="full-body",emotion="happy")
        self.assertEqual(a[0]["character_id"],b[0]["character_id"])
        self.assertEqual(a[0]["seed"],b[0]["seed"])
        self.assertNotEqual(a[0]["file"],b[0]["file"])
        self.assertIn("natural genuine smile",b[0]["prompt"])
        self.assertIn("full length",b[0]["prompt"])
    def test_duplicate_and_reserved_names(self):
        for names in [("Arjun"," arjun "),("Narrator","Meera"),("","Meera")]:
            with self.assertRaises(ValueError):make_options({"version":2,"characters":[{"name":n} for n in names]})
    def test_bounds(self):
        for count in (0,9):
            with self.assertRaises(ValueError):make_options(self.project,count)
        with self.assertRaises(ValueError):make_options(self.project,pose="unsupported")
        with self.assertRaises(ValueError):make_options(self.project,seed=-1)

if __name__=="__main__":unittest.main(verbosity=2)
