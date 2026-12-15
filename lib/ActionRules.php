<?php
namespace FppDonate;

require_once __DIR__.'/ActionConfig.php';

/** Validation and selection only. No command transport. */
final class ActionRules {
    public static function catalog(): array {
        return json_decode((string)file_get_contents(__DIR__.'/action_commands.json'),true,32,JSON_THROW_ON_ERROR);
    }
    public static function validate(array $config): array {
        ActionConfig::validate($config);
        $catalog=self::catalog();
        foreach ($config['actions'] as $action) {
            $spec=$catalog[$action['command']]['args']??null;
            if ($spec===null || count($action['args'])>count($spec)) {
                throw new \InvalidArgumentException('Unsupported command or argument count for action: '.$action['name']);
            }
            foreach ($spec as $index=>$field) {
                if (!array_key_exists($index,$action['args'])) {
                    if ($field['optional']) continue;
                    throw new \InvalidArgumentException('Missing required argument: '.$field['description']);
                }
                $arg=$action['args'][$index];
                $valid=match($field['type']) {
                    'bool'=>in_array($arg,['true','false'],true),
                    'int'=>preg_match('/\A(?:0|-?[1-9][0-9]{0,9})\z/',$arg)===1
                        && (int)$arg>=($field['min']??-2147483648)
                        && (int)$arg<=($field['max']??2147483647),
                    'string','datalist'=>($field['allowBlanks']??false)||trim($arg)!=='',
                    default=>false,
                };
                if (!$valid) throw new \InvalidArgumentException('Invalid argument: '.$field['description'].' ('.$action['name'].')');
            }
        }
        return $config;
    }
    public static function match(array $config,int $amount,string $currency,bool $demo): ?array {
        self::validate($config);
        if ($amount<1 || $amount>4294967295 || !preg_match('/\A[A-Z]{3}\z/',$currency))
            throw new \InvalidArgumentException('Invalid preview amount or currency.');
        if (!$config['enabled'] || ($demo&&!$config['demo_enabled'])) return null;
        $best=null;
        foreach ($config['actions'] as $a) {
            if (!$a['enabled'] || $a['currency']!==$currency || $amount<$a['min_minor'] || ($a['max_minor']!==null && $amount>$a['max_minor'])) continue;
            if ($best===null || $a['priority']>$best['priority']) $best=$a;
        }
        return $best;
    }
    public static function revision(array $config): string {
        return hash('sha256',json_encode($config,JSON_THROW_ON_ERROR));
    }
}
