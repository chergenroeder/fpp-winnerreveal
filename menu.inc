<?php

$menuEntries = Array(
	Array(
		'text' => 'Winner Reveal',
		'type' => 'content',
		'page' => 'winnerreveal.html',
		'wrap' => 1
	),
	Array(
		'text' => 'Winner Reveal - Home',
		'type' => 'help',
		'page' => 'https://github.com/chergenroeder/fpp-winnerreveal',
		'wrap' => 1
	)
);

foreach ($menuEntries as $entry)
{
	if ($entry['type'] != $menu)
		continue;

	if (preg_match('/^http.?:\/\//', $entry['page']))
	{
		printf("<li><a href='%s' target='_blank'>%s</a></li>\n",
			$entry['page'], $entry['text']);
	}
	else
	{
		$nopage = '';
		if (isset($entry['wrap']) && ($entry['wrap'] == 0))
			$nopage = '&nopage=1';

		printf("<li><a href='plugin.php?plugin=%s&page=%s%s'>%s</a></li>\n",
			$plugin, $entry['page'], $nopage, $entry['text']);
	}
}
?>
