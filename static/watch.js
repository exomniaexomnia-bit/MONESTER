// Pre-roll ad countdown, then swap in the YouTube player.
(function () {
  var pl = document.getElementById('pl');
  var cd = document.getElementById('cd');
  var sk = document.getElementById('skip');
  var yt = pl.dataset.yt;
  var t = 5;

  function start() {
    pl.innerHTML = '<iframe src="https://www.youtube.com/embed/' + yt +
      '?autoplay=1" allow="autoplay; fullscreen" allowfullscreen></iframe>';
  }

  var iv = setInterval(function () {
    t--;
    if (t <= 0) { clearInterval(iv); cd.textContent = ''; sk.disabled = false; }
    else { cd.textContent = 'Skip in ' + t; }
  }, 1000);

  sk.onclick = start;
})();
