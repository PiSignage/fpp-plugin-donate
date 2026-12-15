<?php
namespace FppDonate;
require_once __DIR__.'/ActionRules.php';

final class ActionForm {
    public static function parse(mixed $json): array {
        if (!is_string($json) || strlen($json)>65536) throw new \InvalidArgumentException('Invalid action configuration size.');
        try {$data=json_decode($json,true,32,JSON_THROW_ON_ERROR);}
        catch (\JsonException $e) {throw new \InvalidArgumentException('Invalid action configuration JSON.');}
        if (!is_array($data)) throw new \InvalidArgumentException('Invalid action configuration.');
        return ActionRules::validate($data);
    }
    public static function revision(mixed $value): string {
        if (!is_string($value)||!preg_match('/\A[a-f0-9]{64}\z/',$value)) throw new \InvalidArgumentException('Invalid revision. Reload the page.');
        return $value;
    }
    public static function preview(array $config,array $post): ?array {
        $amount=$post['preview_amount']??null;
        $currency=$post['preview_currency']??null;
        $demo=$post['preview_demo']??null;
        if (!is_string($amount)||!preg_match('/\A[1-9][0-9]{0,9}\z/',$amount)||!is_string($currency)||!in_array($demo,[null,'1'],true))
            throw new \InvalidArgumentException('Enter a valid preview amount in minor units.');
        return ActionRules::match($config,(int)$amount,$currency,$demo==='1');
    }
}
