# Foldable workload preflight

This CSV is a static screening of the 20 X5 / XT text files from
[SJTU-IPADS/Spars-artifacts, 2127ad4](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37/Spars/prf/app/src/main/assets/RSTree).
It is not an Android measurement and should not be reported as a speedup or observed count of blocked tasks.
To regenerate from a checkout with Node.js, run
`node audit.cjs /path/to/Spars-artifacts/Spars/prf/app/src/main/assets/RSTree > new.csv`.

The static model approximates TreeParser.cpp and DrawCmd.cpp (default scaling divisor 1.6,
integer positions, inherited visibility, estimated text boxes), DrawTaskList.cpp and
DrawTask.cpp (look back up to five tasks, stop at conflicts, combine compatible draws).
It excludes motion, runtime rendering, actual font coverage, GPU effects, floating-point
round-off differences and scheduling. The live application must verify the model.

The first two counts cover individual circles. The next two concern circle batches.
Nearby pairs are at most two indices apart, consistent with a three-entry collection
window. Of these, nearby_task_AABB_hits counts overlapping task boxes. Successive
columns retain pairs for which no member boxes intersect, exclude pairs with text,
then require separation even after expanding one side by two pixels in all directions.
This margin is a screening heuristic. Runtime correctness requires independent pixel
verification. A candidate does not imply a successful early commit. Actual arrival order,
queue backlog and other dependencies may prevent it.
