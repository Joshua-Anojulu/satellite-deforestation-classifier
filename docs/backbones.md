# Would a frozen DINOv2 do better than the ResNet50?

[Issue 1](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/issues/1)
asks for it: swap the ResNet50 for a small DINOv2 or DINOv3 that somebody else has trained
and that stays as it is. Three experiments answer that. Each was planned on this page before it
ran, so that the result can't decide what counts as a good one. The plans are below the results.

1. **As a drop-in: no.** With a layer on top that learned EuroSAT's ten kinds of land, DINOv2 finds
   forest loss a little worse than the ResNet50 does.
2. **With another question: yes.** With a layer that learned the question itself, was forest lost here,
   the same frozen DINOv2 goes from 0.22 to 0.40, and to 0.51 on pictures without the clouds.
3. **At places nobody chose: yes.** That layer was kept and tried once at twelve places picked at random. Its
   mean F1 there is 0.54. [All twelve](places.md), with their pictures.

![Dot plot of the mean F1 over the eight sites. Asked which of ten kinds of land a square shows, every network
lands between 0.19 and 0.31, close to the 0.19 of calling every square lost. Taught to say whether forest was lost,
DINOv2 small reaches 0.40, and 0.51 without the clouds.](question.png)

## 1. As a drop-in

The rule asked DINOv2 small to beat every one of the newly trained ResNet50s on pictures as in the study, both
as they come and after AdaBN. It beats none of them either way. So the ResNet50 stays.

*3 of the 5 trainings are in. The others are still running.*

F1 against the record, as the mean over the eight sites. For the trained ResNet50s it's the mean over the
trainings, with the lowest and the highest.

<!-- swapped, F1 -->

|  | as in the study, as it comes | as in the study, with AdaBN | without the clouds, as it comes | without the clouds, with AdaBN | in EuroSAT's light, as it comes | in EuroSAT's light, with AdaBN |
| --- | --- | --- | --- | --- | --- | --- |
| ResNet50, trained on EuroSAT (3 times) | 0.24 (0.24 to 0.25) | 0.24 (0.24 to 0.25) | 0.31 (0.30 to 0.32) | 0.28 (0.28 to 0.28) | 0.26 (0.22 to 0.31) | 0.27 (0.27 to 0.27) |
| ResNet50, frozen | 0.20 | 0.10 | 0.22 | 0.11 | 0.26 | 0.11 |
| DINOv2 small, frozen | 0.22 | 0.22 | 0.26 | 0.25 | 0.25 | 0.22 |
| DINOv2 base, frozen | 0.19 | 0.20 | 0.20 | 0.24 | 0.23 | 0.20 |
| NDVI's rule | 0.36 |  | 0.22 |  | 0.17 |  |
| every square called lost | 0.19 |  | 0.19 |  | 0.19 |  |

- **The benchmark says little about the forest.** On EuroSAT's test images the trained ResNet50s are right
  98.4% of the time, DINOv2 base 97.7%, DINOv2 small 97.0%, and the ResNet50 that never saw EuroSAT
  95.9%. DINOv2 base beats the small one there and loses to it here.
- **Size isn't what's missing.** DINOv2 base has four times the weights of the small one and does no better.
- **AdaBN ruins the frozen ResNet50.** Probably because its layer learned from features that were standardised
  with ImageNet's statistics, and AdaBN takes those away.
- **Of the three collapses in the study, one is solid.** At Mai-Ndombe the trained networks stay near zero on all
  three kinds of pictures (0.00 to 0.10). At Tshopo they do as long as the clouds are in the picture (0.03 to 0.08), and they
  cover most of it in 2024. Without them it's 0.26 to 0.31. At Gran Chaco, 0.00 in the study, it's 0.58 to 0.69 on all three.
- **AdaBN helps where the network collapses, and mostly costs elsewhere.** It lifts Tshopo with the clouds (to
  0.20 to 0.25) and Mai-Ndombe without them (to 0.17 to 0.22). Over the eight sites it gains nothing: 0.24 without it and
  0.24 with it, and 0.31 and 0.28 once the clouds are out.

The correlation between flags and losses says the same:

<!-- swapped, correlation -->

|  | as in the study, as it comes | as in the study, with AdaBN | without the clouds, as it comes | without the clouds, with AdaBN | in EuroSAT's light, as it comes | in EuroSAT's light, with AdaBN |
| --- | --- | --- | --- | --- | --- | --- |
| ResNet50, trained on EuroSAT (3 times) | 0.23 (0.22 to 0.25) | 0.22 (0.21 to 0.23) | 0.29 (0.28 to 0.30) | 0.26 (0.25 to 0.27) | 0.27 (0.24 to 0.30) | 0.26 (0.25 to 0.26) |
| ResNet50, frozen | 0.22 | 0.07 | 0.24 | 0.07 | 0.25 | 0.07 |
| DINOv2 small, frozen | 0.21 | 0.21 | 0.25 | 0.24 | 0.23 | 0.22 |
| DINOv2 base, frozen | 0.20 | 0.19 | 0.20 | 0.24 | 0.21 | 0.20 |
| NDVI's rule | 0.30 |  | 0.28 |  | 0.22 |  |
| every square called lost | 0.00 |  | 0.00 |  | 0.00 |  |

Site by site, on pictures as in the study, as it comes:

<!-- swapped, by site -->

|  | Rondônia | São Félix | Mato Grosso | Riau | Tshopo | Mai-Ndombe | Santa Cruz | Gran Chaco | mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ResNet50, seed 42 | 0.27 | 0.31 | 0.43 | 0.04 | 0.08 | 0.00 | 0.14 | 0.63 | 0.24 |
| ResNet50, seed 44 | 0.26 | 0.23 | 0.50 | 0.13 | 0.05 | 0.10 | 0.13 | 0.63 | 0.25 |
| ResNet50, seed 45 | 0.27 | 0.28 | 0.45 | 0.06 | 0.03 | 0.01 | 0.15 | 0.63 | 0.24 |
| DINOv2 small | 0.27 | 0.09 | 0.46 | 0.20 | 0.04 | 0.11 | 0.10 | 0.49 | 0.22 |
| NDVI's rule | 0.47 | 0.28 | 0.70 | 0.13 | 0.46 | 0.36 | 0.00 | 0.50 | 0.36 |
| every square | 0.13 | 0.23 | 0.08 | 0.28 | 0.50 | 0.15 | 0.13 | 0.06 | 0.19 |

## 2. Taught the question itself

The mean F1 over the eight sites, each scored by a layer that has never seen it:

<!-- taught, F1 -->

|  | as in the study | without the clouds | in EuroSAT's light |
| --- | --- | --- | --- |
| greenness, no network | 0.15 | 0.27 | 0.28 |
| colours, no network | 0.27 | 0.41 | 0.31 |
| ResNet50, frozen | 0.33 | 0.41 | 0.33 |
| DINOv2 small, frozen | 0.40 | 0.51 | 0.40 |
| DINOv2 base, frozen | 0.42 | 0.52 | 0.43 |
| NDVI's rule, not taught | 0.36 | 0.22 | 0.17 |

- **By the rule set beforehand** (a higher mean on pictures as in the study, and higher at six or more of the
  eight sites) DINOv2 small beats the frozen ResNet50 (at 6 of 8) and the greenness (at 7). Against the plain
  colours it's a tie: 0.40 against 0.27, but higher at only 5 of 8. Against NDVI's rule it's a tie as well:
  0.40 against 0.36, and higher at 4 of 8.
- **Without the clouds** it beats all of them: the ResNet50 and the colours at 6 of 8, NDVI's rule at 7 of 8.
- **DINOv2 base ties with the small one:** 0.42 against 0.40, and higher at 4 of 8.
- For the ResNet50 the strongest weight decay on offer was picked nearly everywhere. A stronger one
  might do better. That wasn't tried, because the plan didn't have it.

The correlation:

<!-- taught, correlation -->

|  | as in the study | without the clouds | in EuroSAT's light |
| --- | --- | --- | --- |
| greenness, no network | 0.13 | 0.26 | 0.24 |
| colours, no network | 0.24 | 0.38 | 0.29 |
| ResNet50, frozen | 0.26 | 0.35 | 0.27 |
| DINOv2 small, frozen | 0.34 | 0.44 | 0.33 |
| DINOv2 base, frozen | 0.36 | 0.45 | 0.37 |
| NDVI's rule, not taught | 0.30 | 0.28 | 0.22 |

Site by site, on pictures as in the study:

<!-- taught, by site -->

|  | Rondônia | São Félix | Mato Grosso | Riau | Tshopo | Mai-Ndombe | Santa Cruz | Gran Chaco | mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| greenness, no network | 0.25 | 0.12 | 0.15 | 0.25 | 0.29 | 0.15 | 0.02 | 0.00 | 0.15 |
| colours, no network | 0.25 | 0.48 | 0.16 | 0.46 | 0.24 | 0.00 | 0.00 | 0.59 | 0.27 |
| ResNet50, frozen | 0.39 | 0.40 | 0.17 | 0.30 | 0.18 | 0.36 | 0.23 | 0.58 | 0.33 |
| DINOv2 small, frozen | 0.53 | 0.45 | 0.54 | 0.34 | 0.27 | 0.32 | 0.29 | 0.49 | 0.40 |
| DINOv2 base, frozen | 0.55 | 0.43 | 0.56 | 0.37 | 0.18 | 0.27 | 0.28 | 0.70 | 0.42 |
| NDVI's rule, not taught | 0.47 | 0.28 | 0.70 | 0.13 | 0.46 | 0.36 | 0.00 | 0.50 | 0.36 |

## 3. At places picked at random

The layer for others to use (`deforestation/layers/dinov2_small.json`, 18 KB) was taught at all eight sites on
pictures without the clouds. It got one try at each of twelve places that nobody had chosen or looked at:

<!-- drawn by lot -->

|  | the kept layer | taught colours | NDVI's rule | NDVI's rule, pictures as in the study | every square |
| --- | --- | --- | --- | --- | --- |
| Maranhão, Brazil | 0.48 | 0.37 | 0.04 | 0.19 | 0.30 |
| western Amazon, Brazil | 0.66 | 0.70 | 0.02 | 0.04 | 0.10 |
| northern Minas Gerais, Brazil | 0.54 | 0.00 | 0.00 | 0.00 | 0.19 |
| southern Angola | 0.75 | 0.44 | 0.24 | 0.19 | 0.25 |
| Congo Basin | 0.33 | 0.03 | 0.00 | 0.36 | 0.23 |
| east coast of Madagascar | 0.63 | 0.14 | 0.01 | 0.01 | 0.58 |
| Madre de Dios, Peru | 0.65 | 0.74 | 0.32 | 0.39 | 0.23 |
| northern Mato Grosso, Brazil | 0.53 | 0.48 | 0.33 | 0.34 | 0.39 |
| foot of the Andes, Peru | 0.66 | 0.57 | 0.56 | 0.60 | 0.14 |
| central Angola | 0.53 | 0.00 | 0.14 | 0.00 | 0.24 |
| Central Kalimantan, Indonesia | 0.28 | 0.28 | 0.05 |  | 0.19 |
| Bahia, Brazil | 0.39 | 0.21 | 0.03 | 0.17 | 0.30 |
| **mean of the twelve** | 0.54 | 0.33 | 0.14 | 0.21 | 0.26 |
| Kalimantan, the ninth site of the study | 0.27 | 0.18 | 0.01 |  | 0.08 |

- **By the rule set beforehand** (a higher mean, and higher at nine or more of the twelve) it beats the taught colours
  (at 10 of 12) and NDVI's rule (at all 12).
- The 95% interval for its mean is 0.44 to 0.63, by Student's t over the twelve places.
- Over all twelve it flags 18,438 squares. 8,223 of them are lost in the record, 45 of 100, and it finds
  61 of 100 that are.
- **Many of the wrong marks are near misses.** A square counts as lost from 25% on. Of 100 marks 69 have at least 10%
  of their area lost, 78 at least 5% and 88 at least 1%. Of 100 squares in general it's 32, 41 and 55.
- NDVI's rule does better on pictures as in the study (0.36 against 0.22 at the eight sites). So afterwards it got
  those at the twelve places as well, where there were any. It's still lower at 10 of 11.
- Calling every square lost gets 0.58 on the coast of Madagascar, because 41 of 100 squares are lost there. The layer's
  0.63 is little more.

- **Where it goes wrong, as far as one can see.** At the two worst places clouds or haze are left in the picture of
  2016, when only one of the two satellites was up. In Madre de Dios and in northern Mato Grosso it misses whole
  blocks that look like forest in both pictures. Most likely those trees fell after 2016 and have grown back, and
  two pictures can't show that.

## Do it again

`.github/workflows/study.yml` does all three from nothing on GitHub's free machines, without an account anywhere else: fork the
repository, open Actions, study, Run workflow. Only about half of GitHub's machines are fast enough for the five
trainings. One that lands on a slow machine stops at once, and "Re-run failed jobs" draws again. On your own
computer the second and the third are

```bash
python -m deforestation.download_open --kind clear            # the eight sites, without the clouds
python -m deforestation.learn_change dinov2_small             # taught at seven sites, scored at the eighth, eight times
python -m deforestation.learn_change dinov2_small --keep      # taught at all eight, and kept for watch.py
python -m deforestation.watch --places                        # the places that were drawn by lot
```

The numbers here come from the runs
[53291011361](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/actions/runs/53291011361) (pictures, networks, first experiment),
[53297371388](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/actions/runs/53297371388) (second) and
[53309549151](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/actions/runs/53309549151) (third), all of
2 January 2027. `paper/backbones.json` keeps the counts, and `tests/test_backbones_table.py` works every table on this
page out of them again. Two runs of the same thing differ by a few thousandths, because processors differ.

---

## The plans, as they were written

### Two questions

1. **On the benchmark:** does it beat the 98.26% of the ResNet50 on EuroSAT?
2. **In the forest:** does it find forest loss better at the eight sites? This is the one that
   matters here. The ResNet50 falls from 98% to an F1 of 0.17 there, and that isn't for lack of
   room on the benchmark.

### What stays the same

The 27,000 EuroSAT images and their split, 224 px, the colours of every scene matched to
EuroSAT, the 640 m squares, the rule for forest loss, the record of Global Forest Watch and
the way it is scored. Only the classifier changes.

### What is compared

| Classifier | What it is there for |
|---|---|
| ResNet50, trained on EuroSAT | The classifier of the study, trained again five times with different luck (seeds 42 to 46). |
| ResNet50, frozen | The same network before EuroSAT, with one trained layer on top. Without it nobody could tell what comes from DINOv2 and what comes from freezing. |
| DINOv2 small, frozen | What the issue asks for, with one trained layer on top. |
| DINOv2 base, frozen | Four times the size, to see whether size is what's missing. |
| NDVI | Greenness, nothing learned. It had the highest mean in the study. |

Every classifier is scored as it comes and after AdaBN. A vision transformer has no BatchNorm
of its own, so there is one between its features and the layer on top (`src/backbones.py`).

**Why the ResNet50 is trained again.** The trained weights and the pictures of the study are
not in this repository. The pictures are fetched anew, from an archive that needs no account
(`deforestation/download_open.py`), and it holds slightly different files. All classifiers
have to be scored on the same pictures, or the difference could come from the pictures. Five
times, because training has luck in it, and one run alone can't show how much.

### When the backbone gets swapped

If DINOv2 small has a higher mean F1 over the eight sites than **every one** of the five
ResNet50s, in the same setting, with AdaBN or without. If it lands among them, that is a tie
and the ResNet50 stays. EuroSAT doesn't decide.

### How the pictures are checked

NDVI needs no model, so its F1 tells whether the new pictures are as good as the old ones. In
the study its mean was 0.337. If it is far from that here, the two sets of pictures differ
too much for the numbers on this page to be read next to those in the README.

### Added after the first look at the pictures, before any score

The rule of the study is a median over all scenes with at most 25% cloud. Where few scenes pass
it, the clouds stay in the picture: at Tshopo the one of 2024 is the middle of two scenes, and
most of it is cloud. So every classifier is scored on a second kind of pictures as well: every
scene of the season, with the cloudy pixels taken out by ESA's own map of each scene, and of the
days that are left the value that a quarter of them lie below, because haze only ever makes a
pixel brighter (`--kind clear`). That rule was picked out of eight by looking at the pictures of
Tshopo, Mai-Ndombe, Riau and Santa Cruz. The first kind shows what the classifiers make of the
pictures as the study made them. The second shows what they make of the forest.

At that point no classifier had been scored on either kind. NDVI had been scored on the first
one and on an earlier try of the second.

### Added after the first scores, before those that decide

Known by then: NDVI on all pictures, DINOv2 small at all eight sites on the first kind and at most
of them on the others, and the frozen ResNet50 at six sites on the second kind. Not known: any score
of a ResNet50 that was trained on EuroSAT, on any kind of pictures, and any of DINOv2 base.

**A third kind of pictures.** EuroSAT was cut from the light as it arrives at the satellite
(Level-1C). The study uses the light as worked out for the ground (Level-2A) and stretches the
colours of every scene until they match those of EuroSAT on average. That also stretches a scene
that is nothing but forest until it is as varied as ten kinds of land. The same scenes exist as
Level-1C, and the authors of EuroSAT publish the command that made their pictures, so these need no
stretching (`--kind eurosat`). The idea is older than any score of a classifier. The code was
written when the first two scores of the frozen ResNet50 were known, both on the second kind.

**A second measure.** F1 has a floor in this study, and it isn't 0: whoever calls every square lost
gets a mean F1 of 0.194 over these eight sites. So the tables have a line for that. And next to
every F1 stands the correlation between the flags and the losses (Matthews'), where flagging
everything and guessing both get 0.

**The rule, made exact.** It looks at the first kind of pictures and at F1, as planned. "In the same
setting" means that DINOv2 small has to beat all five as they come, and all five after AdaBN. One
of the two isn't enough. The other pictures and the second measure can't turn a no into a yes. If
one of them contradicts a yes, the ResNet50 stays as well.

### A second experiment: teach it the question itself

*Written before its first run. Known by then: all of the above, and nothing about this.*

With a frozen backbone, the layer on top takes seconds to train. So it doesn't have to learn ten
kinds of European land first. It can learn what is really asked: was forest lost in this square?
For that it gets the features of both pictures of a square, and the record of Global Forest Watch
at seven of the eight sites. Then it is scored at the eighth, which it has never seen. That is done
eight times, so that every site is the unseen one once (`deforestation/learn_change.py`).

- **Everything is settled by the seven sites alone:** how strong the weight decay is, from which
  probability on a square counts as lost, and whether the features are standardised over each
  picture by itself (the idea of AdaBN) or over the seven sites. Each of the seven is left out in
  turn, and the choice with the highest mean F1 over them is used at the eighth.
- **It learns from squares that don't overlap** and is scored on all of them, like everything else.
- **The rivals:** the same layer on the frozen ResNet50 and on DINOv2 base, and on two things that
  need no network at all. One is the mean and the spread of the four bands in each picture
  (`colours`). The other is the mean and the spread of NDVI alone (`greenness`). If one of these two
  does as well, then the question was the trouble, and the backbone adds nothing.
- **What counts as better:** a higher mean F1 on the first kind of pictures, and a higher F1 at six
  or more of the eight sites. Anything else is a tie.
- **What it can't show:** the record teaches it and the record scores it, so it may learn the
  record's habits as well. NDVI's rule never sees the record. To be fair to it, the taught greenness
  is its stand-in.

### A third test: places drawn by lot

*Written when the second experiment had its results for DINOv2 small, and before a layer was kept or any
of these places was drawn.*

The layer that is kept for others to use is taught at all eight sites, on DINOv2 small and on the
pictures without the clouds, because that did best. It is set up as before, by leaving each site out
in turn. So no site of the study can say any more how good it is. New places can.

- **Twelve places, drawn by lot** (`deforestation/places.py`): a box of 0.25 by 0.25 degrees anywhere
  on Earth between the latitudes of the northernmost and the southernmost site. It counts if the record
  has at least 3% of its squares as lost, as at every site of the study, and if it touches none of them.
  A place without a picture in one of the two years, or with more than 1% of it missing, is replaced by
  the next one. Nobody looks at a place before the layer has had its one try there.
- **The ninth site of the study gets one try too.** Kalimantan was left out because of the clouds in
  2016. It is counted apart.
- **The rivals:** the taught colours, kept in the same way, and NDVI's rule.
- **What counts as better:** a higher mean F1 over the twelve, and a higher F1 at nine or more of them.
- If the layer isn't better than both, the README doesn't recommend it.

### A fourth experiment: the infrared as well

*Written before its first run. Known by then: everything above, and all the results.*

DINOv2 only gets red, green and blue, in a picture whose colours were stretched until they match
EuroSAT's. So it never sees the infrared, and it can't know how bright the land really is. The taught
colours know both, and no shapes: the mean and the spread of four bands in both pictures. This
experiment gives the one layer both at once (`dinov2_small+colours`).

- Everything else stays as it was: taught at seven sites, set up by the seven, scored at the eighth. It
  runs on the pictures without the clouds, because those are what the kept layer gets.
- **What counts as better:** a higher mean F1 than DINOv2 small alone, and a higher F1 at six or more of
  the eight sites. Only then a layer with both is kept.
- The first twelve places of the lot have been looked at by now. So a new layer would get its one try at
  the next twelve, and so would the old one. The new one takes over if its mean F1 is higher there, and
  if it is higher at nine or more of them.
- If it isn't better at the eight sites, the old layer stays, and nobody tries anything at the next twelve.

And one count that no rule hangs on. A square is lost if the record has at least 25% of it as lost. Of the
squares that the kept layer marked at the first twelve places, how many have at least 1, 5 or 10%?
