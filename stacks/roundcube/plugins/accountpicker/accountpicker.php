<?php
class accountpicker extends rcube_plugin
{
    public $task = 'login|logout';

    function init()
    {
        $this->add_hook('template_object_loginform', [$this, 'loginform']);
        $this->include_stylesheet($this->local_skin_path() . '/accountpicker.css');
        $this->include_script('accountpicker.js');
    }

    function loginform($args)
    {
        $picker = '<div id="accountpicker" class="accountpicker">'
            . '<label for="ap-account">Account</label>'
            . '<select id="ap-account" class="form-control">'
            . '<option value="">Type username below, or pick…</option>'
            . '<option value="me@chrismaldonado.net">me@chrismaldonado.net</option>'
            . '<option value="contact@chrismaldonado.net">contact@chrismaldonado.net</option>'
            . '<option value="business@chrismaldonado.net">business@chrismaldonado.net</option>'
            . '<option value="contact@vexrack.com">contact@vexrack.com</option>'
            . '<option value="chris@dobasmp.net">chris@dobasmp.net</option>'
            . '</select></div>';
        $args['content'] = $picker . $args['content'];
        return $args;
    }
}
