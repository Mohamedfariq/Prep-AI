import shutil
import unittest

from app.integrations.judge0_client import Judge0Client, TestCase
from app.routers.recommendations import _default_starter_code, _match_coding_bank
from app.services.oa_engine.coding_bank import CodingBank


class TestCodeExecutionSandboxAndProblemSpecs(unittest.IsolatedAsyncioTestCase):
    async def test_python_js_c_cpp_java_sandbox_execution(self):
        cases = [
            TestCase(input="13 4", expected_output="2"),
            TestCase(input="21 21", expected_output="0"),
            TestCase(input="14 13", expected_output="-1"),
        ]
        codes = {
            "python": "import sys\nn, k = map(int, sys.stdin.read().split())\nprint(-1 if (n & k) != k else bin(n ^ k).count('1'))\n",
            "javascript": "const [n, k] = require('fs').readFileSync(0,'utf8').trim().split(/\\s+/).map(Number);\nif ((n & k) !== k) console.log(-1); else console.log((n ^ k).toString(2).split('1').length - 1);\n",
        }
        if shutil.which("gcc"):
            codes["c"] = (
                '#include <stdio.h>\n'
                'int main(){int n,k,c=0; if(scanf("%d %d",&n,&k)!=2)return 0;'
                'if((n&k)!=k){printf("-1");return 0;} int x=n^k; while(x){c+=x&1;x>>=1;} printf("%d",c); return 0;}\n'
            )
        if shutil.which("g++"):
            codes["cpp"] = (
                "#include <bits/stdc++.h>\nusing namespace std;\n"
                "int main(){int n,k; if(!(cin>>n>>k))return 0; if((n&k)!=k) cout<<-1; else cout<<__builtin_popcount(n^k); return 0;}\n"
            )
        if shutil.which("javac") and shutil.which("java"):
            codes["java"] = (
                "import java.util.*;\npublic class Main { public static void main(String[] args){ "
                "Scanner sc=new Scanner(System.in); int n=sc.nextInt(), k=sc.nextInt(); "
                "System.out.println((n&k)!=k ? -1 : Integer.bitCount(n^k)); } }\n"
            )

        for lang, code in codes.items():
            res = await Judge0Client.execute_code(code, lang, cases)
            self.assertEqual(res.status, "Accepted", f"{lang} failed: {res.details}")
            self.assertEqual(res.test_cases_passed, 3)

        if shutil.which("g++"):
            bad_cpp = await Judge0Client.execute_code("int main(){ undeclared_var = 1; }", "cpp", cases[:1])
            self.assertEqual(bad_cpp.status, "Compilation Error")
            self.assertEqual(bad_cpp.test_cases_passed, 0)

        if shutil.which("javac") and shutil.which("java"):
            wa_java = await Judge0Client.execute_code(
                "public class Main { public static void main(String[] a){ System.out.println(999); } }",
                "java",
                cases[:1],
            )
            self.assertEqual(wa_java.status, "Wrong Answer")
            self.assertEqual(wa_java.test_cases_passed, 0)

    def test_curated_bank_matching_and_5_language_starter_templates(self):
        starter = _default_starter_code("Number of Bit Changes to Make Two Integers Equal")
        for lang in ("python", "javascript", "java", "cpp", "c"):
            self.assertIn(lang, starter)
            self.assertTrue(starter[lang].strip())

        for qid, title in (
            ("3226", "Number of Bit Changes to Make Two Integers Equal"),
            ("796", "Rotate String"),
            ("1598", "Crawler Log Folder"),
            ("1030", "Matrix Cells in Distance Order"),
            ("1", "Two Sum"),
        ):
            matched = _match_coding_bank(qid, title=title)
            self.assertIsNotNone(matched, f"Expected match for {qid}: {title}")
            self.assertGreaterEqual(len(matched.visible_test_cases), 2)
            self.assertGreater(len(matched.description), 40)

        self.assertGreaterEqual(len(CodingBank.get_all()), 27)
