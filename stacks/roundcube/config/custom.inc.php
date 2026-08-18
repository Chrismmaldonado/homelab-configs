<?php

// Stable across container recreates (session password encryption)
$config['des_key'] = 'd0ba5mpMailDesKey9xK2mQ7v';

$config['imap_conn_options'] = [
    'ssl' => [
        'verify_peer'       => false,
        'verify_peer_name'  => false,
        'allow_self_signed' => true,
    ],
];

$config['smtp_conn_options'] = [
    'ssl' => [
        'verify_peer'       => false,
        'verify_peer_name'  => false,
        'allow_self_signed' => true,
    ],
];

// 465 = implicit TLS (ssl://). tls:// is STARTTLS and hangs on 465.
$config['smtp_host'] = 'ssl://192.168.1.213:465';
$config['smtp_user'] = '%u';
$config['smtp_pass'] = '%p';

$config['username_domain'] = 'dobasmp.net';
$config['mail_domain'] = 'dobasmp.net';
$config['product_name'] = 'dobasmp.net Mail';
$config['log_logins'] = true;
$config['session_lifetime'] = 60;

// Behind Cloudflare tunnel: client IP varies / is forwarded
$config['use_https'] = true;
$config['ip_check'] = false;
$config['proxy_whitelist'] = ['127.0.0.1', '::1', '192.168.0.0/16', '172.16.0.0/12'];
