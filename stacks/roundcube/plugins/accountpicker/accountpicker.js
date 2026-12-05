document.addEventListener('DOMContentLoaded', function () {
  var sel = document.getElementById('ap-account');
  var user = document.getElementById('rcmloginuser');
  if (!sel || !user) return;
  sel.addEventListener('change', function () {
    if (sel.value) user.value = sel.value;
    user.focus();
  });
});
