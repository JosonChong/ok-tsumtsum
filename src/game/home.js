// Closes whatever is open and goes to the home page. Takes the settings of start().
function goHome(settings) {
  ts = new Tsum(settings['jpVersion'], settings['specialScreenRatio'], settings['langTaiwan'] ? LogsTW : Logs);
  ts.debug = settings['debugGame'];
  ts.autoLaunch = settings['autoLaunchApp'];
  Config.debugLogs = settings['debugLogs'];
  if (ts.findPage(1, 200) === 'GamePause') throw 'A game is paused, end it first.';
  ts.goFriendPage();
}
