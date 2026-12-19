<?php
/*
 * Plugin API endpoints for fpp-winnerreveal, mounted by FPP under
 * /api/plugin/fpp-winnerreveal/ and passed to the Python daemon on port 32341.
 */

define('FPPWR_DAEMON_BASE', 'http://127.0.0.1:32341/api/plugin/winnerreveal/');

function getEndpointsfppwinnerreveal() {
    $e = array();
    foreach (array('status', 'config', 'lineup', 'models', 'playlists', 'fonts', 'preview', 'version') as $p)
        $e[] = array('method' => 'GET', 'endpoint' => $p, 'callback' => 'fppwinnerrevealGet');
    foreach (array('config', 'lineup', 'lineup/clear', 'lineup/random', 'fetch', 'feed/check', 'testmode', 'play', 'next', 'stop',
                   'daemon/stop', 'daemon/restart') as $p)
        $e[] = array('method' => 'POST', 'endpoint' => $p, 'callback' => 'fppwinnerrevealPost');
    $e[] = array('method' => 'POST', 'endpoint' => 'daemon/start', 'callback' => 'fppwinnerrevealDaemonStart');
    return $e;
}

// The endpoint after /api/plugin/fpp-winnerreveal/, and the query string
function fppwinnerrevealPath() {
    $uri = $_SERVER['REQUEST_URI'];
    $q = '';
    if (($i = strpos($uri, '?')) !== false) { $q = substr($uri, $i); $uri = substr($uri, 0, $i); }
    $marker = '/plugin/fpp-winnerreveal/';
    $i = strpos($uri, $marker);
    $path = $i === false ? '' : substr($uri, $i + strlen($marker));
    if (!preg_match('#^[a-z/]+$#', $path)) $path = 'status';
    return array($path, preg_replace('/[^A-Za-z0-9=&?]/', '', $q));
}

function fppwinnerrevealRequest($method) {
    list($path, $q) = fppwinnerrevealPath();
    $opts = array('http' => array('method' => $method, 'timeout' => 15, 'ignore_errors' => true));
    if ($method === 'POST') {
        $body = file_get_contents('php://input');
        $opts['http']['header'] = "Content-Type: application/json\r\n";
        $opts['http']['content'] = ($body === false || $body === '') ? '{}' : $body;
    }
    $resp = @file_get_contents(FPPWR_DAEMON_BASE . $path . $q, false, stream_context_create($opts));
    if ($resp === false) {
        return json(array('error' => 'winnerreveal daemon not running'));
    }
    $data = json_decode($resp, true);
    if ($data === null) {
        return json(array('error' => 'invalid response from daemon'));
    }
    return json($data);
}

function fppwinnerrevealGet()  { return fppwinnerrevealRequest('GET'); }
function fppwinnerrevealPost() { return fppwinnerrevealRequest('POST'); }

function fppwinnerrevealDaemonStart() {
    $alive = @file_get_contents(FPPWR_DAEMON_BASE . 'status');
    if ($alive !== false) {
        return json(array('status' => 'already_running'));
    }
    // fppd runs command scripts as root, which the daemon needs to write the
    // overlay buffer; the web server runs as fpp.
    $body = json_encode(array('command' => 'Winner Reveal - Start', 'multisyncCommand' => false,
                              'multisyncHosts' => '', 'args' => array()));
    $ctx = stream_context_create(array('http' => array(
        'method' => 'POST', 'header' => "Content-Type: application/json\r\n",
        'content' => $body, 'timeout' => 5, 'ignore_errors' => true)));
    $sent = @file_get_contents('http://127.0.0.1/api/command', false, $ctx);
    if ($sent === false) {
        return json(array('status' => 'error', 'error' => "couldn't reach FPP's command API"));
    }
    usleep(1200000);
    $alive = @file_get_contents(FPPWR_DAEMON_BASE . 'status');
    return json(array('status' => $alive !== false ? 'running' : 'starting'));
}

?>
