# WM RESULT TABLES

## DESCRIPTIVE
| condition name   | encoding time   |   count |   mean |   std |   min |   25% |   50% |   75% |   max |
|------------------|-----------------|---------|--------|-------|-------|-------|-------|-------|-------|
| visual           | long            |      88 |  0.732 | 0.116 | 0.462 | 0.654 | 0.731 | 0.808 | 0.962 |
| visual           | short           |      88 |  0.666 | 0.116 | 0.385 | 0.577 | 0.673 | 0.74  | 0.885 |
| semantic         | long            |      88 |  0.747 | 0.113 | 0.462 | 0.654 | 0.731 | 0.817 | 0.962 |
| semantic         | short           |      88 |  0.623 | 0.116 | 0.346 | 0.538 | 0.628 | 0.692 | 0.846 |
| mixed            | long            |      88 |  0.604 | 0.157 | 0.308 | 0.5   | 0.615 | 0.723 | 0.962 |
| mixed            | short           |      88 |  0.491 | 0.106 | 0.154 | 0.423 | 0.5   | 0.538 | 0.692 |

## ANOVA
| Source                         |   ddof1 |   ddof2 |     F |    p unc |     ng2 |
|--------------------------------|---------|---------|-------|----------|---------|
| condition name                 |       1 |      87 |  1.81 | 0.182    | 0.00372 |
| encoding time                  |       1 |      87 | 85.8  | 1.29e-14 | 0.149   |
| condition name * encoding time |       1 |      87 | 11.3  | 0.00115  | 0.0157  |

## POSTHOC
| Contrast                       | condition name   | A        | B        |     T |   dof |    p unc |   cohen |
|--------------------------------|------------------|----------|----------|-------|-------|----------|---------|
| condition name                 | -                | visual   | semantic |  1.35 |    87 | 0.182    |   0.145 |
| condition name                 | -                | visual   | mixed    |  9.76 |    87 | 1.26e-15 |   1.44  |
| condition name                 | -                | semantic | mixed    | 11.6  |    87 | 2.77e-19 |   1.32  |
| encoding time                  | -                | long     | short    | 10.6  |    87 | 2.4e-17  |   1.16  |
| condition name * encoding time | visual           | long     | short    |  5.06 |    87 | 2.34e-06 |   0.576 |
| condition name * encoding time | semantic         | long     | short    |  9.11 |    87 | 2.63e-14 |   1.09  |
| condition name * encoding time | mixed            | long     | short    |  7.41 |    87 | 7.81e-11 |   0.845 |