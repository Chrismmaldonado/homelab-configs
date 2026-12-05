<?php

// Stable across container recreates (session password encryption)
$config['des_key'] = 'd0ba5mpMailDesKey9xK2mQ7v';

// Stalwart presents a local self-signed TLS cert on IMAP/SMTP.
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

// Talk to Stalwart over the shared Docker network. Hairpin via
// 192.168.1.213:993 from inside Roundcube fails TLS (unexpected EOF).
$config['imap_host'] = 'ssl://stalwart:993';
$config['smtp_host'] = 'ssl://stalwart:465';
$config['smtp_user'] = '%u';
$config['smtp_pass'] = '%p';

// Full email in username (account picker fills it). Do not auto-append a domain.
$config['username_domain'] = '';
$config['username_domain_forced'] = false;
$config['mail_domain'] = 'chrismaldonado.net';
$config['product_name'] = 'chrismaldonado.net Mail';
$config['log_logins'] = true;
$config['session_lifetime'] = 60;

$config['plugins'] = array_values(array_unique(array_merge($config['plugins'] ?? [], [
    'archive',
    'zipdownload',
    'accountpicker',
])));

// HTML compose on by default so the branded signature renders (logo + links)
$config['htmleditor'] = 1;
$config['sig_above'] = false;

// Behind Cloudflare tunnel: client IP varies / is forwarded
$config['use_https'] = true;
$config['ip_check'] = false;
$config['proxy_whitelist'] = ['127.0.0.1', '::1', '192.168.0.0/16', '172.16.0.0/12'];
