# Would a frozen DINOv2 do better than the ResNet50?

[Issue 1](https://github.com/Joshua-Anojulu/satellite-deforestation-classifier/issues/1)
asks for it: swap the ResNet50 for a small DINOv2 or DINOv3 that somebody else has trained
and that stays as it is. This page says how the two are compared. Most of it was written before the
first run, so that the result can't decide what counts as a good one. What came later says so.

## Two questions

1. **On the benchmark:** does it beat the 98.26% of the ResNet50 on EuroSAT?
2. **In the forest:** does it find forest loss better at the eight sites? This is the one that
   matters here. The ResNet50 falls from 98% to an F1 of 0.17 there, and that isn't for lack of
   room on the benchmark.

## What stays the same

The 27,000 EuroSAT images and their split, 224 px, the colours of every scene matched to
EuroSAT, the 640 m squares, the rule for forest loss, the record of Global Forest Watch and
the way it is scored. Only the classifier changes.

## What is compared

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

## When the backbone gets swapped

If DINOv2 small has a higher mean F1 over the eight sites than **every one** of the five
ResNet50s, in the same setting, with AdaBN or without. If it lands among them, that is a tie
and the ResNet50 stays. EuroSAT doesn't decide.

## How the pictures are checked

NDVI needs no model, so its F1 tells whether the new pictures are as good as the old ones. In
the study its mean was 0.337. If it is far from that here, the two sets of pictures differ
too much for the numbers on this page to be read next to those in the README.

## Added after the first look at the pictures, before any score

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

## Added after the first scores, before those that decide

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

## A second experiment: teach it the question itself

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

## A third test: places drawn by lot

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
