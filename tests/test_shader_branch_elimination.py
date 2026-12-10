# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Run the production Ryujinx BranchElimination pass on phi-bearing and phi-free CFGs."""
import html
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests.test_shader_perspective_cancellation import require_dotnet10

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'nxnative/dm/third_party/ryujinx/src/Ryujinx.Graphics.Shader/Ryujinx.Graphics.Shader.csproj'

HARNESS = r'''
using System;
using System.Reflection;

static class Check
{
    static readonly Assembly Shader = Assembly.Load("Ryujinx.Graphics.Shader");
    static Type T(string name) => Shader.GetType("Ryujinx.Graphics.Shader.IntermediateRepresentation." + name, true);
    static readonly Type Operand = T("Operand"), Operation = T("Operation"), PhiNode = T("PhiNode"),
        Instruction = T("Instruction"), BasicBlock = T("BasicBlock");
    static readonly MethodInfo RunPass = Shader.GetType("Ryujinx.Graphics.Shader.Translation.Optimizations.BranchElimination", true)
        .GetMethod("RunPass", BindingFlags.Public | BindingFlags.Static);

    static object E(string type, string value) => Enum.Parse(T(type), value);
    static object Local() => Activator.CreateInstance(Operand, E("OperandType", "LocalVariable"));
    static object Label() => Activator.CreateInstance(Operand, E("OperandType", "Label"));
    static object Constant(int v) => Activator.CreateInstance(Operand, E("OperandType", "Constant"), v);
    static Array Sources(params object[] s) { var a = Array.CreateInstance(Operand, s.Length); for (int i = 0; i < s.Length; i++) a.SetValue(s[i], i); return a; }
    static object NewBlock(int index) => Activator.CreateInstance(BasicBlock, index);
    static void SetProp(object obj, string name, object val) => obj.GetType().GetProperty(name).SetValue(obj, val);
    static object GetProp(object obj, string name) => obj.GetType().GetProperty(name).GetValue(obj);
    static void AddOp(object blk, object node) => blk.GetType().GetMethod("Append").Invoke(blk, new[] { node });
    static void Require(bool ok, string msg) { if (!ok) throw new Exception(msg); }

    static Array BlockArray(params object[] blks)
    {
        var arr = Array.CreateInstance(BasicBlock, blks.Length);
        for (int i = 0; i < blks.Length; i++) arr.SetValue(blks[i], i);
        return arr;
    }

    static bool TestCase(bool withEmptyMiddle, bool phiOnBranchOnly, bool phiOnEmptyMiddle)
    {
        object b0 = NewBlock(0);
        object bEmpty = withEmptyMiddle ? NewBlock(1) : null;
        object bFall = NewBlock(withEmptyMiddle ? 2 : 1);
        object bMerge = NewBlock(withEmptyMiddle ? 3 : 2);

        object lblMerge = Label();
        object cond = Local();

        // b0: BranchIfTrue cond -> lblMerge (Branch = bMerge, Next = bEmpty ?? bFall)
        AddOp(b0, Activator.CreateInstance(Operation, E("Instruction", "BranchIfTrue"), lblMerge, Sources(cond)));
        SetProp(b0, "Branch", bMerge);
        SetProp(b0, "Next", bEmpty ?? bFall);

        if (bEmpty != null)
        {
            SetProp(bEmpty, "Next", bFall);
        }

        // bFall: unconditional Branch -> lblMerge (simulates block whose MOVs were copy-propagated into PhiNode)
        AddOp(bFall, Activator.CreateInstance(Operation, E("Instruction", "Branch"), lblMerge, Sources()));
        SetProp(bFall, "Branch", bMerge);

        // bMerge: optional PhiNode referencing b0 and either bFall or bEmpty
        if (phiOnBranchOnly || phiOnEmptyMiddle)
        {
            object phi = Activator.CreateInstance(PhiNode, Local());
            var addSource = PhiNode.GetMethod("AddSource");
            addSource.Invoke(phi, new object[] { b0, Constant(1) });
            addSource.Invoke(phi, new object[] { phiOnEmptyMiddle ? bEmpty : bFall, Constant(0) });
            AddOp(bMerge, phi);
        }
        AddOp(bMerge, Activator.CreateInstance(Operation, E("Instruction", "Return"), (object)null, Sources()));

        Array blocks = bEmpty != null ? BlockArray(b0, bEmpty, bFall, bMerge) : BlockArray(b0, bFall, bMerge);
        bool eliminated = (bool)RunPass.Invoke(null, new object[] { blocks, b0 });
        bool branchIsNull = GetProp(b0, "Branch") == null;
        Require(eliminated == branchIsNull, "Return value disagrees with b0.Branch");
        return eliminated;
    }

    public static void Main()
    {
        // 1. Direct branch-only fall-through referenced by PhiNode: MUST preserve branch.
        Require(!TestCase(false, true, false), "Branch over phi-source block was wrongly eliminated");

        // 2. Empty intermediate block + branch-only block, phi on branch-only: MUST preserve branch.
        Require(!TestCase(true, true, false), "Branch over empty+phi-source block was wrongly eliminated");

        // 3. Empty intermediate block + branch-only block, phi on empty block: MUST preserve branch.
        Require(!TestCase(true, false, true), "Branch over phi-source empty block was wrongly eliminated");

        // 4. Genuine redundant branch with NO phi references along fall-through: MUST still eliminate.
        Require(TestCase(false, false, false), "Phi-free redundant branch should still be eliminated");
        Require(TestCase(true, false, false), "Phi-free redundant branch over empty block should still be eliminated");

        Console.WriteLine("branch elimination: PASS (5 CFG cases)");
    }
}
'''


class BranchEliminationTests(unittest.TestCase):
    def test_production_branch_elimination_preserves_phi_sources(self):
        dotnet = os.environ.get('DOTNET') or shutil.which('dotnet')
        require_dotnet10(dotnet)
        with tempfile.TemporaryDirectory(prefix='nx2a_br_elim_') as directory:
            work = Path(directory).resolve()
            project = work / 'Check.csproj'
            project.write_text(
                '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
                '<TargetFramework>net10.0</TargetFramework><Nullable>disable</Nullable>'
                '</PropertyGroup><ItemGroup><ProjectReference Include="' + html.escape(str(PROJECT), quote=True) +
                '" /></ItemGroup></Project>',
                encoding='utf-8',
            )
            (work / 'Program.cs').write_text(HARNESS, encoding='utf-8')
            result = subprocess.run(
                [dotnet, 'build', str(project), '-c', 'Release', '--artifacts-path', str(work / 'artifacts'),
                 '-p:NuGetAudit=false', '--nologo', '-v:q'],
                capture_output=True, text=True, errors='replace', timeout=180,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            dll = work / 'artifacts/bin/Check/release/Check.dll'
            result = subprocess.run([dotnet, str(dll)], capture_output=True, text=True, errors='replace', timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('branch elimination: PASS (5 CFG cases)', result.stdout)


if __name__ == '__main__':
    unittest.main()
