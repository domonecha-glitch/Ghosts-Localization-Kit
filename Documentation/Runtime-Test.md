# GLK v1.2 runtime acceptance

**Passed:** the two sample strings, GLK FONT TEST and GLK CUSTOM FONT, appeared as the campaign menu button and its description. Selected glyphs were visibly heavier with the custom Impact raster, readable and within the menu boxes.

**Control:** the same isolated game was restarted after restoring only its original campaign atlas FF. Both strings still appeared, with the thinner base glyphs. The Arabic labels on neighboring buttons remained readable. This comparison separates the effect of the font patch from the effect of the text patch.

The GLK fixture changed 11 files in the isolated installation. The test used the existing single-player launcher. The original game and final installer were not targets. This run did not test in-mission dialogue or other modes. Runtime screenshots and the temporary asset-derived patch are kept outside the distributable release.
After the comparison, all 11 changed paths were restored on the test copy. The corresponding original installation files matched their pre-test SHA-256 hashes.
