package com.algobani.monitor;
import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Base64;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.OutputStream;

@CapacitorPlugin(name="ReportSaver")
public class ReportSaver extends Plugin {
  @PluginMethod public void save(PluginCall call) {
    String name=call.getString("filename","");
    String data=call.getString("data","");
    if(!name.matches("Algobani_[A-Za-z0-9_-]+\\.xlsx") || data.isEmpty() || data.length()>20000000) {
      call.reject("Invalid report"); return;
    }
    Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
    intent.putExtra(Intent.EXTRA_TITLE,name);
    startActivityForResult(call,intent,"saved");
  }
  @ActivityCallback private void saved(PluginCall call, ActivityResult result) {
    if(call==null)return;
    if(result.getResultCode()!=Activity.RESULT_OK || result.getData()==null || result.getData().getData()==null){
      JSObject o=new JSObject();o.put("cancelled",true);call.resolve(o);return;
    }
    Uri uri=result.getData().getData();
    try {
      byte[] bytes=Base64.decode(call.getString("data"),Base64.DEFAULT);
      try(OutputStream out=getContext().getContentResolver().openOutputStream(uri,"w")){
        if(out==null)throw new java.io.IOException("No output stream");
        out.write(bytes);out.flush();
      }
      String name=call.getString("filename");
      try(Cursor c=getContext().getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
        if(c!=null&&c.moveToFirst())name=c.getString(0);
      }catch(Exception ignored){}
      JSObject o=new JSObject();o.put("name",name);o.put("cancelled",false);call.resolve(o);
    } catch(Exception e){call.reject("Report could not be saved",e);}
  }
}
