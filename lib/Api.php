<?php
namespace FppDonate;
final class ApiException extends \RuntimeException {}
final class Api {
    public function __construct(private string $server, private ?\Closure $transport=null) { $this->server=Storage::url($server); }
    private function request(string $method,string $path,?array $body=null,?string $token=null): array {
        if ($this->transport) return ($this->transport)($method,$this->server.$path,$body,$token);
        if (!function_exists('curl_init')) throw new ApiException('PHP cURL is unavailable.');
        $ch=curl_init($this->server.$path); $response='';
        $headers=['Accept: application/json'];
        if ($body!==null) $headers[]='Content-Type: application/json';
        if ($token!==null) $headers[]='Authorization: Bearer '.$token;
        try {
            curl_setopt_array($ch,[CURLOPT_CUSTOMREQUEST=>$method,CURLOPT_HTTPHEADER=>$headers,CURLOPT_FOLLOWLOCATION=>false,CURLOPT_PROTOCOLS=>CURLPROTO_HTTPS,CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>12,CURLOPT_PROXY=>'',CURLOPT_WRITEFUNCTION=>static function($ch,$chunk)use(&$response){if(strlen($response)+strlen($chunk)>65536)return 0;$response.=$chunk;return strlen($chunk);}]);
            if ($body!==null) curl_setopt($ch,CURLOPT_POSTFIELDS,json_encode($body,JSON_THROW_ON_ERROR));
            if(curl_exec($ch)===false) throw new ApiException('Server request failed. Check network and TLS certificate.');
            $status=curl_getinfo($ch,CURLINFO_RESPONSE_CODE);
            return [$status,json_decode($response,true)];
        } finally {curl_close($ch);}
    }
    private function failure(int $status): never {
        throw new ApiException(match($status){401=>'Authentication rejected. Controller may be disabled or credentials revoked.',422=>'Invalid, expired or already-used pairing code.',429=>'Too many requests. Try again later.',403=>'Server denied the request.',default=>'Unexpected server response. Check server availability.'});
    }
    public function pair(string $code): array {
        if(!preg_match('/\A[0-9]{8}\z/',$code))throw new \InvalidArgumentException('Enter an eight-digit pairing code.');
        [$status,$data]=$this->request('POST','/api/fpp/pair',['code'=>$code]);
        if($status!==200)$this->failure($status);
        if(!is_array($data)||!is_string($data['controller_uuid']??null)||!preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/i',$data['controller_uuid'])||!is_string($data['token']??null)||!preg_match('/\A[a-f0-9]{64}\z/',$data['token'])||($data['token_type']??null)!=='Bearer')throw new ApiException('Invalid pairing response. Check the controller in Laravel before retrying.');
        return ['controller_uuid'=>$data['controller_uuid'],'token'=>$data['token']];
    }
    public function verify(array $credential): array {
        if(($credential['server_url']??null)!==$this->server||!is_string($credential['token']??null)||!preg_match('/\A[a-f0-9]{64}\z/',$credential['token']))throw new ApiException('Credential server mismatch or invalid token.');
        [$status,$data]=$this->request('GET','/api/fpp/controller',null,$credential['token']);
        if($status!==200)$this->failure($status);
        if(!is_array($data)||($data['controller_uuid']??null)!==($credential['controller_uuid']??null)||!is_string($data['name']??null)||($data['is_active']??null)!==true)throw new ApiException('Unexpected controller identity or status.');
        return ['name'=>$data['name'],'controller_uuid'=>$data['controller_uuid']];
    }
}
