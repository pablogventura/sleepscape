# Decisions

## Grey noise

Grey noise is white noise multiplied by the inverse A-weighting amplitude from IEC 61672-1, with the curve normalized so 1 kHz is 0 dB. A full ISO 226 contour depends on a phon level we do not know, so it is not used. The catalog description says this in the product.

## Two listeners

Admin traffic uses port 8099, including Ingress. The MP3 uses port 8098 and has no admin routes. A speaker does not need the admin token. The token is in the path of the stream URL, so anyone who can open that URL can hear the mix.

## FFmpeg raw PCM

Raw s16le on stdin is not a container. FFmpeg probes it and, with the default probe size, holds the output until stdin closes. The encoder passes `-fflags nobuffer -probesize 32 -analyzeduration 0` before `-i pipe:0`, and `id3v2_version 0` so the output starts with an MPEG frame.

## Slider law

Perceived level is not linear in the slider. The gain is `slider ** 2.5`. Zero stays zero, so a slider at the bottom is silence.

## SciPy

SciPy is a development extra used to estimate spectral slopes in tests. The add-on image does not install it.
