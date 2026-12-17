//9 has words
//Jingle Bells: James Lord Pierpont (1857), in the public domain.
U0 Song()
{
  SettingsPush; //See $LK,"SettingsPush",A="MN:SettingsPush"$
  Fs->text_attr=WHITE<<4+GREEN;
  Fs->task_end_cb=&SndTaskEndCB;
  MusicSettingsRst;
  music.tempo= 3.200;
  music.stacatto_factor= 0.850;
  try {
    while (!ScanKey) {
      DocClear;
      "$$GREEN$$Jingle Bells\n\n$$FG$$";
      Play("4qEEhEqEEhE","Jin\0gle \0bells, \0jin\0gle \0bells,\n\0");
      Play("4qEGq.CeDwE","jin\0gle \0all \0the \0way!\n\0");
      Play("4qFFq.FeFqFEEeEEqEDDEhDG","Oh \0what \0fun \0it \0is \0to \0ride \0in \0a \0one-\0horse \0o\0pen \0sleigh, \0hey!\n\0");
      Play("4qEEhEqEEhE","Jin\0gle \0bells, \0jin\0gle \0bells,\n\0");
      Play("4qEGq.CeDwE","jin\0gle \0all \0the \0way!\n\0");
      Play("4qFFq.FeFqFEEeEEqGGFDwC","Oh \0what \0fun \0it \0is \0to \0ride \0in \0a \0one-\0horse \0o\0pen \0sleigh!\n\0");
      '\n';
    }
  } catch
    PutExcept;
  DocClear;
  SettingsPop;
}

Song;
