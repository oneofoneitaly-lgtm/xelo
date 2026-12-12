# XELO — audio studio locale · by Adryh Projects

Separa voce e beat, pulisce la voce e trasforma un cantato nella tua voce. Tutto sul tuo PC.

**© 2026 Adryh Projects**. Lingue: English, Italiano, Español, Français, Deutsch. Tema chiaro e scuro.
Font Inter (SIL Open Font License).

## Installazione
1. Scarica **Xelo.exe** da *Releases*.
2. Aprilo. Se Windows mostra "PC protetto": *Ulteriori informazioni → Esegui comunque* (l'exe non è firmato).
3. Sul desktop compare **Xelo**: usa quello (il file scaricato puoi cancellarlo).
4. Premi **INSTALL** (solo la prima volta, serve internet: diversi GB).

Requisiti: Windows 10/11 a 64 bit, 8 GB di RAM (meglio 16), 15 GB liberi.
Con una scheda NVIDIA è molto più veloce; senza funziona lo stesso, ma la voce richiede parecchi minuti.

Xelo si aggiorna da solo: a ogni apertura controlla se c'è una versione nuova.

## Uso
- **Separa**: trascina la canzone → `Voce.wav` e `Beat.wav`.
- **Pulisci**: toglie doppie, eco, riverbero, rumori e sporco.
- **La mia voce**: registra la tua voce una volta, trascina un cantato → esce con la tua voce,
  con lo stesso flow, ritmo e intonazione, anche già rimesso sul beat.

  Se incolli il testo, le parole escono più chiare.
- **Allena la mia voce**: aggiungi registrazioni della tua voce (almeno 1 minuto, meglio 10+) e premi
  il bottone: il motore si adatta a te e la conversione ti somiglia di più. Con NVIDIA è veloce, solo con il
  processore può richiedere ore.
- **Da vocale**: registra la guida (il beat suona in cuffia) o trascina un vocale, incolla il testo
  → pezzo mixato con la tua voce.
  Stili: Melodico, Trap, Drill, Rap, Pop, R&B, Reggaeton, Rock, Indie, Lo-fi, Naturale, Atmosferico.
- **Mix**: autotune (tonalità automatica), EQ, de-esser, compressore, delay, riverbero, air e master;
  voce + beat → `Mix finale.wav`.

I risultati finiscono in `Musica\Xelo`. Trasforma solo voci e brani che hai il permesso di usare.

## Motori usati
[python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (modelli RoFormer) e
[Seed-VC](https://github.com/Plachtaa/seed-vc) (GPL-3.0). Xelo è distribuito con licenza GPL-3.0.
