<?php
namespace FppDonate;

require_once __DIR__.'/ActionConfig.php';
require_once __DIR__.'/ActionRules.php';
require_once __DIR__.'/ActionHistory.php';

final class Storage {
    public const HOSTED = 'https://donate.fpp-zettle.co.uk';
    private string $config;
    private string $private;
    public function __construct(string $directory) {
        $this->config = rtrim($directory, '/').'/plugin.fpp-plugin-donate.json';
        $this->private = rtrim($directory, '/').'/fpp-plugin-donate-private';
        if (is_link($this->private) || !is_dir($this->private) || (fileperms($this->private)&0777)!==0700) throw new \RuntimeException('Private storage unavailable. Run plugin installer.');
    }
    public static function url(string $url): string {
        $url = rtrim(trim($url), '/');
        $p = parse_url($url);
        if (!filter_var($url,FILTER_VALIDATE_URL) || !$p || ($p['scheme']??'')!=='https' || empty($p['host']) || isset($p['user'],$p['pass']) || isset($p['user']) || isset($p['pass']) || isset($p['query']) || isset($p['fragment']) || !empty($p['path']) || preg_match('/[\\\\\s]/',$url)) throw new \InvalidArgumentException('Enter an HTTPS server origin without a path, query or credentials.');
        return $url;
    }
    private function read(string $path): array {
        if (is_link($path) || !is_file($path) || (fileperms($path)&0777)!==0600) throw new \RuntimeException('Invalid storage file or permissions.');
        $data=json_decode((string)file_get_contents($path),true,512,JSON_THROW_ON_ERROR);
        if (!is_array($data)) throw new \RuntimeException('Invalid storage data.');
        return $data;
    }
    private function write(string $path,array $data): void {
        if (is_link($path) || (file_exists($path)&&!is_file($path))) throw new \RuntimeException('Unsafe storage path.');
        $tmp=tempnam(dirname($path),'.donate-');
        if ($tmp===false) throw new \RuntimeException('Cannot create temporary file.');
        try {
            if (!chmod($tmp,0600) || file_put_contents($tmp,json_encode($data,JSON_THROW_ON_ERROR|JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES)."\n")===false || !rename($tmp,$path)) throw new \RuntimeException('Cannot save storage.');
        } finally { if (is_file($tmp)) unlink($tmp); }
    }
    private function locked(callable $fn): mixed {
        $path=$this->private.'/storage.lock';
        if (is_link($path)) throw new \RuntimeException('Unsafe lock.');
        $old=umask(0077); try {$f=fopen($path,'c');} finally {umask($old);}
        if (!$f) throw new \RuntimeException('Cannot open lock.');
        try {if (!flock($f,LOCK_EX)) throw new \RuntimeException('Cannot lock storage.'); return $fn();} finally {fclose($f);}
    }
    public function config(): array {
        $c=$this->read($this->config);
        if (($c['schema_version']??null)!==1 || !is_bool($c['enabled']??null) || !is_string($c['server_url']??null)) throw new \RuntimeException('Invalid configuration.');
        self::url($c['server_url']); return $c;
    }
    public function save(bool $enabled,string $url): void {
        $url=self::url($url);
        $this->locked(function() use($enabled,$url){$c=$this->config(); $credential=$this->credentials(); if ($credential && $credential['server_url']!==$url) throw new \InvalidArgumentException('Remove pairing before changing server.'); $c['enabled']=$enabled; $c['server_url']=$url; $this->write($this->config,$c);});
    }
    public function credentials(): ?array {
        $p=$this->private.'/credentials.json';
        if (!file_exists($p)&&!is_link($p)) return null;
        $c=$this->read($p);
        if (!is_string($c['token']??null)||!preg_match('/\A[a-f0-9]{64}\z/',$c['token'])||!is_string($c['controller_uuid']??null)||!preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/i',$c['controller_uuid'])||!is_string($c['server_url']??null)) throw new \RuntimeException('Invalid credentials.');
        self::url($c['server_url']); return $c;
    }
    public function storeCredentials(string $server,string $uuid,string $token): void {
        $server=self::url($server);
        if (!preg_match('/\A[a-f0-9]{64}\z/',$token)||!preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/i',$uuid)) throw new \InvalidArgumentException('Invalid credentials.');
        $this->locked(function() use($server,$uuid,$token){if ($this->config()['server_url']!==$server || $this->credentials()!==null) throw new \RuntimeException('Server changed or credentials already exist.'); $this->write($this->private.'/credentials.json',['server_url'=>$server,'controller_uuid'=>$uuid,'token'=>$token]);});
    }
    // Remove only the credential file, including malformed regular files.
    public function removeCredentials(): void {
        $this->locked(function(){
            $p=$this->private.'/credentials.json';
            clearstatcache(true,$p);
            if (is_link($p)) throw new \RuntimeException('Unsafe credential path.');
            if (!file_exists($p)) return;
            if (!is_file($p) || !@unlink($p)) throw new \RuntimeException('Cannot remove credentials.');
        });
    }
    private function readActions(): array {
        $p=$this->private.'/actions.json';
        clearstatcache(true,$p);
        if (!file_exists($p)&&!is_link($p)) return ActionConfig::defaults();
        if (is_link($p) || !is_file($p) || filesize($p)>65536) throw new \RuntimeException('Invalid action storage.');
        return ActionConfig::validate($this->read($p));
    }
    public function actions(): array {
        return $this->locked(fn()=>$this->readActions());
    }
    public function saveActions(array $config, ?string $revision=null): void {
        $config=ActionConfig::validate($config);
        $this->locked(function() use($config,$revision){
            if ($revision!==null && !hash_equals(ActionRules::revision($this->readActions()),$revision))
                throw new \InvalidArgumentException('Action settings changed in another request. Reload the page before saving.');
            $this->write($this->private.'/actions.json',$config);
        });
    }
    public function actionHistory(): array {
        return ActionHistory::read($this->private);
    }
    public function csrf(): string {
        return $this->locked(function(){ $p=$this->private.'/csrf.json'; if (!file_exists($p)&&!is_link($p)) $this->write($p,['token'=>bin2hex(random_bytes(32))]); $t=$this->read($p)['token']??null; if (!is_string($t)||!preg_match('/\A[a-f0-9]{64}\z/',$t)) throw new \RuntimeException('Invalid CSRF storage.'); return $t; });
    }
}
