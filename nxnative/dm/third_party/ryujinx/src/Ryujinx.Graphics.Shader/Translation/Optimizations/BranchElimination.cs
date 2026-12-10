using Ryujinx.Graphics.Shader.IntermediateRepresentation;
using System;
using System.Collections.Generic;

namespace Ryujinx.Graphics.Shader.Translation.Optimizations
{
    static class BranchElimination
    {
        public static bool RunPass(BasicBlock[] blocks, BasicBlock block)
        {
            if (block.HasBranch && IsRedundantBranch(blocks, block, Next(block)))
            {
                block.Branch = null;

                return true;
            }

            return false;
        }

        private static bool IsRedundantBranch(BasicBlock[] blocks, BasicBlock block, BasicBlock nextBlock)
        {
            // Here we check that:
            // - The current block ends with a branch.
            // - The next block only contains a branch.
            // - The branch on the next block is unconditional.
            // - Both branches are jumping to the same location.
            // In this case, the branch on the current block can be removed,
            // as the next block is going to jump to the same place anyway.

            if (nextBlock?.Operations.First?.Value is not Operation next)
            {
                return false;
            }

            if (next.Inst != Instruction.Branch)
            {
                return false;
            }

            Operation current = (Operation)block.GetLastOp();

            if (current.Dest != next.Dest)
            {
                return false;
            }

            // nxnative: a block along the fall-through chain (block.Next..nextBlock) may look empty
            // or branch-only only because Copy propagation deleted its MOVs after hoisting them into
            // a PhiNode. PhiFunctions.Remove will later append a copy into every PhiSource block, so
            // removing the branch makes the taken path fall through and execute that phi copy too.
            // Yoshi's Crafted World's UE4 Bokeh DOF scatter VS (fb21f6a2429ef46e) has @!P0 SYNC over
            // a 2-MOV block that zeroes QuadWidth/QuadHeight for sub-quads 1..3; deleting the branch
            // zeroed sub-quad 0 too, dropping uniform sky tiles to black and flickering giant hexagons.
            return !HasPhiSourceInRange(blocks, block.Next, nextBlock);
        }

        private static bool HasPhiSourceInRange(BasicBlock[] blocks, BasicBlock first, BasicBlock last)
        {
            for (int blkIndex = 0; blkIndex < blocks.Length; blkIndex++)
            {
                for (LinkedListNode<INode> node = blocks[blkIndex].Operations.First; node != null; node = node.Next)
                {
                    if (node.Value is not PhiNode phi)
                    {
                        break;
                    }

                    for (int index = 0; index < phi.SourcesCount; index++)
                    {
                        BasicBlock phiBlock = phi.GetBlock(index);

                        for (BasicBlock b = first; b != null; b = b.Next)
                        {
                            if (phiBlock == b)
                            {
                                return true;
                            }

                            if (b == last)
                            {
                                break;
                            }
                        }
                    }
                }
            }

            return false;
        }

        private static BasicBlock Next(BasicBlock block)
        {
            block = block.Next;

            while (block != null && block.Operations.Count == 0)
            {
                if (block.HasBranch)
                {
                    throw new InvalidOperationException("Found a bogus empty block that \"ends with a branch\".");
                }

                block = block.Next;
            }

            return block;
        }
    }
}
