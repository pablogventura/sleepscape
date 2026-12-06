# Uso

SleepScape mezcla el paisaje en la computadora que lo ejecuta y envía un solo MP3 al parlante. Podés cerrar el navegador y el audio sigue. Cada fuente reproduce un loop ya armado. Algunas son grabaciones de otras personas y el crédito está en la descripción de la fuente. El resto lo generó SleepScape.

1. Elegí la habitación y el dispositivo. Un dispositivo "simulado" no es un Google Home real.
2. Subí los deslizadores. En cero, esa fuente queda en silencio. La curva es `deslizador ** 2.5`, así que los valores bajos bajan más de lo que parece.
3. Reproducir. El estado pasa a PLAYING cuando el encoder está andando. DEGRADED significa que algún dispositivo rechazó la orden y el audio local sigue.
4. El temporizador y la línea de tiempo cortan con un fundido. Parada de emergencia baja el volumen y corta más rápido.

## Volumen y bebés

El programa trabaja en dBFS, la escala digital. Eso no es dBA ni la presión sonora en la cuna. Hugh y otros, Pediatrics 2014, midieron 14 máquinas de ruido blanco: todas superaban 50 dBA a 30 cm y tres superaban 85 dBA. La AAP, Pediatrics 2023, recomienda alejar el aparato de la cuna, usar el volumen más bajo y no dejarlo toda la noche. El límite de 85 dBA / 8 h es laboral, no infantil. Este texto no es una garantía de seguridad.

## Grabaciones

Si la página está en un contexto seguro (https o localhost), podés grabar unos segundos con el micrófono. Si no, grabá con otra aplicación y subí el archivo. El servidor no guarda el audio dentro de la base: lo deja en disco y anota el hash.
