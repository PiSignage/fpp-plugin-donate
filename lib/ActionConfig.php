<?php
namespace FppDonate;

/** Local action configuration only; never executes commands. */
final class ActionConfig {
    public static function defaults(): array {
        return ['schema_version'=>1,'enabled'=>false,'demo_enabled'=>false,'actions'=>[]];
    }
    private static function keys(array $data,array $keys): void {
        if (count($data)!==count($keys) || array_diff($keys,array_keys($data))) throw new \InvalidArgumentException('Unexpected action configuration fields.');
    }
    private static function integer(mixed $v,int $min,int $max): bool {
        return is_int($v) && $v >= $min && $v <= $max;
    }
    private static function text(mixed $v,int $max,bool $empty=false): bool {
        return is_string($v) && strlen($v)<=$max && ($empty || trim($v)!=='') && !preg_match('/[\x00-\x1f\x7f]/',$v) && preg_match('//u',$v)===1;
    }
    public static function validate(array $c): array {
        $keys=['schema_version','enabled','demo_enabled','actions'];
        // Existing Stage 13.7.6BC configurations remain valid, with execution off.
        if (array_key_exists('execute_enabled',$c)) {
            $keys[]='execute_enabled';
            if (!is_bool($c['execute_enabled'])) throw new \InvalidArgumentException('Invalid execution setting.');
        }
        self::keys($c,$keys);
        if ($c['schema_version']!==1 || !is_bool($c['enabled']) || !is_bool($c['demo_enabled']) || !is_array($c['actions']) || !array_is_list($c['actions']) || count($c['actions'])>100) throw new \InvalidArgumentException('Invalid action configuration.');
        $ids=[];
        foreach ($c['actions'] as $a) {
            if (!is_array($a)) throw new \InvalidArgumentException('Invalid action.');
            self::keys($a,['id','name','enabled','currency','min_minor','max_minor','command','args','priority']);
            if (!is_string($a['id']) || !preg_match('/\A[a-f0-9]{32}\z/',$a['id']) || isset($ids[$a['id']]) || !self::text($a['name'],100) || !is_bool($a['enabled']) || !is_string($a['currency']) || !preg_match('/\A[A-Z]{3}\z/',$a['currency']) || !self::integer($a['min_minor'],1,4294967295) || ($a['max_minor']!==null && !self::integer($a['max_minor'],$a['min_minor'],4294967295)) || !self::text($a['command'],100) || !self::integer($a['priority'],0,10000) || !is_array($a['args']) || !array_is_list($a['args']) || count($a['args'])>20) throw new \InvalidArgumentException('Invalid action fields.');
            foreach ($a['args'] as $arg) if (!self::text($arg,256,true)) throw new \InvalidArgumentException('Invalid command argument.');
            $ids[$a['id']]=true;
        }
        if (strlen(json_encode($c,JSON_THROW_ON_ERROR|JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES)."\n")>65536) throw new \InvalidArgumentException('Action configuration too large.');
        return $c;
    }
}
