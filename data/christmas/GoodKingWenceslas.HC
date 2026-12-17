//9 has words
//Good King Wenceslas: the notes are Terry's, from SongTask() in
//::/Demo/Games/Wenceslas.HC, the original's Christmas game; the words are
//the ones its PopUpOk shows, John Mason Neale's (1853). Public domain.
U0 Song()
{
  SettingsPush; //See $LK,"SettingsPush",A="MN:SettingsPush"$
  Fs->text_attr=WHITE<<4+BLUE;
  Fs->task_end_cb=&SndTaskEndCB;
  MusicSettingsRst;
  music.tempo= 2.480;
  music.stacatto_factor= 0.902;
  try {
    while (!ScanKey) {
      DocClear;
      "$$PURPLE$$Good King Wenceslas\n\n$$FG$$";
      Play("5eCCCDCC4qGeAGAB5qCC","Good \0King \0Wen\0ces\0las \0looked \0out\n\0On \0the \0feast \0of \0Ste\0phen,\n\0");
      Play("5eCCCDCC4qGeAGAB5qCC","When \0the \0snow \0lay \0round \0a\0bout,\n\0Deep \0and \0crisp \0and \0e\0ven.\n\0");
      Play("5eGFEDEDqC4eAGAB5qCC","Bright\0ly \0shone \0the \0moon \0that \0night,\n\0Though \0the \0frost \0was \0cru\0el.\n\0");
      '\n';
    }
  } catch
    PutExcept;
  DocClear;
  SettingsPop;
}

Song;
