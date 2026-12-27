// Collects the rewards of the missions: today's, and those of whatever event is on. The home tab puts a red "!"
// on each kind that has something new, and all their pages have the same button "collect all",
// which sends them to the mailbox.
(function () {
  var HOURS = 3;
  var TAB = {x: 35, y: 985}, collect = false;

  var upstreamStart = start;
  start = function (settings) {
    collect = !!settings.collectRewards;
    return upstreamStart(settings);
  };

  var upstreamTask = TaskController.prototype.newTask;
  TaskController.prototype.newTask = function (name) {
    if (name === 'taskAutoBuyBoxes' && collect) {
      upstreamTask.call(this, 'collectRewards', ts.taskCollectRewards.bind(ts), HOURS * 3600 * 1000, 0);
    }
    return upstreamTask.apply(this, arguments);
  };

  Tsum.prototype.taskCollectRewards = function () {
    if (this.findPage() === 'GamePause') return;
    this.goFriendPage();
    var count = 0, seen = [];
    while (seen.length < 6 && this.isRunning && homeTab(this)) {
      var next = newMark(this, seen);
      if (!next) break;
      seen.push(next.x);
      this.tap(next);
      this.sleep(3000);
      var all = __button('all');
      if (all) {
        this.tap(JSON.parse(all));
        this.sleep(1500);
        var sure = __button('ok');  // "Send all presents to the mailbox?"
        if (sure) {
          this.tap(JSON.parse(sure));
          this.sleep(3000);
          count++;
        }
      }
      for (var tries = 0; tries < 12 && this.isRunning && !atHome(this); tries++) this.exitUnknownPage();
    }
    log('Rewards: looked at ' + seen.length + ', collected ' + count);
    this.goFriendPage();
  };

  // A mark on a button that wasn't opened yet; some stay after all is collected. They move, one look can miss one.
  function newMark(game, seen) {
    for (var look = 0; look < 4 && game.isRunning; look++) {
      var found = JSON.parse(__rewardMarks()).filter(function (mark) {
        return seen.every(function (x) { return Math.abs(x - mark.x) > 60; });
      });
      if (found.length) return found[0];
      game.sleep(400);
    }
    return null;
  }

  function atHome(game) { return game.findPage(1, 300) === 'ProfilePage'; }

  function homeTab(game) {
    for (var tries = 0; tries < 3; tries++) {
      if (atHome(game)) return true;
      game.tap(TAB);
      game.sleep(1500);
    }
    return atHome(game);
  }
})();
