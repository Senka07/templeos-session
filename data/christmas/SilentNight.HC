//9 has words
//Silent Night: Franz Gruber's melody (1818), John Freeman Young's
//English words (1859). Both in the public domain.
U0 Song()
{
  SettingsPush; //See $LK,"SettingsPush",A="MN:SettingsPush"$
  Fs->text_attr=WHITE<<4+RED;
  Fs->task_end_cb=&SndTaskEndCB;
  MusicSettingsRst;
  music.tempo= 1.700;
  music.stacatto_factor= 0.950;
  try {
    while (!ScanKey) {
      DocClear;
      "$$RED$$Silent Night\n\n$$FG$$";
      Play("4q.GeAqGh.E","Si\0\0lent \0night, \0");
      Play("4q.GeAqGh.E","ho\0\0ly \0night!\n\0");
      Play("5hDqD4h.B","All \0is \0calm, \0");
      Play("5hCqC4h.G","all \0is \0bright.\n\0");
      Play("4hAqA5q.C4eBqAq.GeAqGh.E","Round \0yon \0Vir\0gin \0Mo\0ther \0and \0Child.\n\0\0");
      Play("4hAqA5q.C4eBqAq.GeAqGh.E","Ho\0ly \0in\0fant \0so \0ten\0der \0and \0mild,\n\0");
      Play("5hDqDq.FeD4qB5h.Ch.E","Sleep \0in \0heav\0en\0ly \0peace,\n\0\0");
      Play("5qC4qGqEq.GeFqDh.C","Sleep \0in \0heav\0en\0ly \0peace.\n\0\0");
      '\n';
    }
  } catch
    PutExcept;
  DocClear;
  SettingsPop;
}

Song;
