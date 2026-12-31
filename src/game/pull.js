// Pulls Tsums from one box in the store, 10 at a time where possible, until nothing is left to pull.
// Returns why it stopped. Takes the settings of start(), pullLimit (0 = none), pullTen and pullBox:
// a kind of store.py, 'event2' for the second event box, or '' for the one the game selects.
function pullTsums(settings) {
  var RESULTS = ['BoxPurchasedPage', 'FriendInfo', 'ClosePage'];
  var result = '', pulled = 0, failures = 0, useTen = settings['pullTen'];
  var limit = settings['pullLimit'] || Infinity;
  ts = new Tsum(settings['jpVersion'], settings['specialScreenRatio'], settings['langTaiwan'] ? LogsTW : Logs);
  ts.debug = settings['debugGame'];
  ts.autoLaunch = settings['autoLaunchApp'];
  Config.debugLogs = settings['debugLogs'];
  while (ts.isRunning && !result) pull();
  return result;

  // The 10x button is right of the 1x one, and yellow like it when available.
  function buyTenButton() {
    var img = ts.screenshot();
    var yellow = [838, 883, 933, 978].filter(function (x) {
      var point = {x: x, y: 540, r: 255, g: 204, b: 10};
      return isSameColor(point, ts.getColor(img, point), 45);
    });
    releaseImage(img);
    return yellow.length >= 3 ? {x: 908, y: 605} : null;
  }

  // The chosen box in the store, null if it isn't there.
  function chosenBox() {
    var second = settings['pullBox'] === 'event2';
    return JSON.parse(__storeBoxes()).filter(function (box) {
      return box.kind === (second ? 'event' : settings['pullBox']);
    })[second ? 1 : 0] || null;
  }

  function finish(reason) {
    result = 'Pulling finished: ' + reason + ' Pulled ' + pulled + '.';
  }

  // Returns when it is lost or nothing is left to pull.
  function pull() {
    if (ts.findPage(1, 200) === 'GamePause') return finish('a game is paused, end it first.');
    ts.goTsumsPage();
    var before = pulled, idle = 0, soldOut = 0, missing = 0, bought = 0, amount = 0;  // amount: asked for, not confirmed yet
    while (ts.isRunning && idle < 45) {
      var page = ts.findPageObject(1, 200), name = page === null ? '' : page.name;
      idle++;
      if (name === 'TsumTsumStorePage') {
        if (pulled >= limit) return finish('reached the number you set.');
        if (settings['pullBox']) {  // never buys from another one
          var box = chosenBox();
          if (box === null || !box.selected) {
            soldOut = 0;
            if (box !== null) {
              ts.tap(box);
              ts.sleep(1000);
            } else if (++missing === 6) {  // the store fades in
              return finish('the chosen box is not in the store.');
            }
            ts.sleep(500);
            continue;
          }
          missing = 0;
        }
        var button = ts.getStoreBuyOneButton(page);
        if (button !== null) {
          soldOut = 0;
          var ten = useTen && limit - pulled >= 10 && button === page.buyOne ? buyTenButton() : null;
          amount = ten ? 10 : 1;
          ts.tap(ten || button);
        } else if (++soldOut === 6) {  // the button fades in, so look more than once
          return finish('the selected box is sold out.');
        }
      } else if (name === 'ConfirmPurchasePage') {
        bought = amount || bought;
        amount = 0;
        ts.tap(page.next);
      } else if (name === 'TapOpenPage') {
        if (bought) {  // paid, and the boxes are here
          pulled += bought;
          bought = 0;
          log('Pulled ' + pulled);
        }
        idle = 0;
        ts.tap(page.next);
      } else if (name === 'TapToNextPage') {
        idle = 0;
        ts.tap(page.next);
      } else if (RESULTS.indexOf(name) >= 0) {
        // To the script, a capsule's ticket is FriendInfo; a Tsum with a music badge and the list
        // after a 10x purchase are ClosePage. Their close buttons are in the same places.
        ts.tap(page.next);
      } else if (name === 'Received') {  // "the store was updated", or "you collected all the Tsums"
        if (amount === 10) useTen = false;  // or "almost sold out, buy 1 at a time"
        amount = 0;
        ts.tap(page.back);
      } else if (name === 'TsumsPage') {
        ts.tap(page.store);
        ts.sleep(2000);
      } else if (name === 'OutOfMedals') {  // also OutOfCoins in pages.js
        ts.tap(page.back);  // cancel
        if (amount !== 10 && bought !== 10) return finish('not enough coins.');
        useTen = false;
        amount = bought = 0;
      } else if (name === 'NetworkTimeout') {
        ts.tap(page.next);  // retry
      }
      ts.sleep(500);
    }
    failures = pulled > before ? 0 : failures + 1;
    if (failures === 3) finish('could not get any further in the store.');
  }
}
